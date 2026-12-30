"""LLMClient: 등급(tier)만 받아 제공사 순서대로 호출하고, 폴백·차단 기억·비용 상한을 처리한다.

규칙 (구현 계획서 '무료 한도 초과 시 OpenAI 폴백'):
- 429 → 바로 다음 제공사. 일일 한도면 다음 리셋(태평양 자정)까지, 아니면 쿨다운 동안 건너뜀.
- 5xx·시간 초과 → 한 번 재시도 후 다음 제공사.
- 유료 제공사 이번 달 비용이 상한의 80%면 경고 로그, 100%면 호출 중단.
- 지금까지 충전한 금액(credit_usd)을 다 써도 호출 중단. 추가 결제는 사람이 정한 뒤 설정값을 올린다.
- premium이 모두 실패하면 cheap으로 강등. 그래도 실패하면 AllProvidersFailed
  → 서비스 코드가 프롬프트 파일의 고정 질문을 보여 준다 (사용자 흐름은 멈추지 않음).
"""
import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from app.llm.base import (
    LLMResponse,
    Prompt,
    Provider,
    ProviderError,
    RateLimitError,
    TransientError,
)

log = logging.getLogger("llm")
PACIFIC = ZoneInfo("America/Los_Angeles")


class AllProvidersFailed(Exception):
    def __init__(self, notes: list[str]):
        super().__init__("; ".join(notes))
        self.notes = notes


@dataclass
class ModelsConfig:
    tiers: dict[str, list[dict]]
    downgrade: dict[str, str]
    pricing: dict[str, tuple[float, float]]
    paid_providers: set[str]
    cooldown_sec: int

    @classmethod
    def load(cls, path: Path) -> "ModelsConfig":
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        return cls(
            tiers=raw["tiers"],
            downgrade=raw.get("downgrade", {}),
            pricing={k: tuple(v) for k, v in (raw.get("pricing") or {}).items()},
            paid_providers=set(raw.get("paid_providers", [])),
            cooldown_sec=int(raw.get("rate_limit_cooldown_sec", 60)),
        )


def next_pacific_midnight(now: float | None = None) -> float:
    """Gemini 일일 한도(RPD)는 태평양 시간 자정에 초기화된다."""
    dt = datetime.fromtimestamp(now or time.time(), PACIFIC)
    tomorrow = (dt + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return tomorrow.timestamp()


class LLMClient:
    def __init__(
        self,
        providers: dict[str, Provider],
        config: ModelsConfig,
        monthly_budget_usd: float,
        spent_this_month: Callable[[set[str]], float],
        alert_ratio: float = 0.8,
        clock: Callable[[], float] = time.time,
        credit_usd: float | None = None,
        spent_total: Callable[[set[str]], float] | None = None,
    ):
        self.providers = providers
        self.config = config
        self.monthly_budget_usd = monthly_budget_usd
        self.spent_this_month = spent_this_month  # DB에서 유료 제공사 이번 달 비용 합계
        self.alert_ratio = alert_ratio
        self.clock = clock
        self.credit_usd = credit_usd  # 지금까지 충전한 금액. 다 쓰면 다음 달이 되어도 부르지 않는다
        self.spent_total = spent_total
        # 차단 기억. 키는 "제공사:모델"(모델별 한도) 또는 "제공사"(계정 전체 차단).
        self._blocked_until: dict[str, float] = {}
        self._alerted_month: str | None = None

    # ---- 비용 ----
    def cost_of(self, model: str, tokens_in: int, tokens_out: int) -> float:
        p_in, p_out = self.config.pricing.get(model, (0.0, 0.0))
        return (tokens_in * p_in + tokens_out * p_out) / 1_000_000

    def credit(self) -> tuple[float, float, str]:
        """(지금까지 쓴 금액, 충전한 금액, ok | near | out). 추가 결제가 필요해지기 전에 알리는 데 쓴다."""
        limit = self.credit_usd or 0.0
        spent = self.spent_total(self.config.paid_providers) if self.spent_total else 0.0
        ratio = spent / limit if limit > 0 else 1.0
        return spent, limit, "out" if ratio >= 1 else "near" if ratio >= self.alert_ratio else "ok"

    def _budget_ok(self) -> bool:
        if self.credit_usd is not None:
            spent, limit, level = self.credit()
            if level != "ok":
                log.warning("충전한 유료 LLM 금액 %.2f / %.2f USD 사용", spent, limit)
            if level == "out":
                return False
        spent = self.spent_this_month(self.config.paid_providers)
        ratio = spent / self.monthly_budget_usd if self.monthly_budget_usd > 0 else 1.0
        month = datetime.now().strftime("%Y-%m")
        if ratio >= self.alert_ratio and self._alerted_month != month:
            self._alerted_month = month
            # TODO: 베타 운영 시 이메일/슬랙 알림으로 바꾼다
            log.warning("유료 LLM 월 비용 %.2f / 상한 %.2f USD (%.0f%%)", spent, self.monthly_budget_usd, ratio * 100)
        return ratio < 1.0

    def _is_blocked(self, provider: str, model: str) -> bool:
        now = self.clock()
        return self._blocked_until.get(provider, 0) > now or self._blocked_until.get(f"{provider}:{model}", 0) > now

    # ---- 호출 ----
    async def generate(self, prompt: Prompt, tier: str, json_schema: dict | None = None) -> LLMResponse:
        notes: list[str] = []
        current: str | None = tier
        while current:
            for entry in self.config.tiers.get(current, []):
                pname, model = entry["provider"], entry["model"]
                provider = self.providers.get(pname)
                if provider is None:
                    notes.append(f"{pname}: 설정 안 됨")
                    continue
                if self._is_blocked(pname, model):
                    notes.append(f"{pname}:{model}: 429 차단 기억 중")
                    continue
                if pname in self.config.paid_providers and not self._budget_ok():
                    notes.append(f"{pname}: 비용 상한 도달")
                    continue
                asked = replace(prompt, effort=entry.get("effort"), timeout=entry.get("timeout"))
                for attempt in (1, 2):
                    try:
                        res = await provider.complete(model, asked, json_schema)
                        data = parse_json(res.text)
                        cost = self.cost_of(model, res.tokens_in, res.tokens_out)
                        notes.append(f"{current}→{pname}:{model}")
                        return LLMResponse(
                            data=data,
                            provider=pname,
                            model=model,
                            tokens_in=res.tokens_in,
                            tokens_out=res.tokens_out,
                            cost_estimate=cost,
                            route_notes=notes,
                        )
                    except RateLimitError as e:
                        until = next_pacific_midnight(self.clock()) if e.daily else self.clock() + self.config.cooldown_sec
                        self._blocked_until[pname if e.whole_provider else f"{pname}:{model}"] = until
                        notes.append(f"{pname}:{model}: 429{'(일일)' if e.daily else ''}")
                        break
                    except TransientError as e:
                        notes.append(f"{pname}: 일시 오류 {attempt}회 ({str(e)[:80]})")
                        continue  # 한 번 재시도
                    except (ProviderError, ValueError) as e:
                        notes.append(f"{pname}: 오류 ({str(e)[:80]})")
                        break
            nxt = self.config.downgrade.get(current)
            if nxt:
                notes.append(f"{current}→{nxt} 강등")
            current = nxt
        raise AllProvidersFailed(notes)


def parse_json(text: str) -> dict:
    t = text.strip()
    if t.startswith("```"):
        t = t.strip("`")
        t = t[t.find("{") :]
    start, end = t.find("{"), t.rfind("}")
    if start < 0 or end < 0:
        raise ValueError(f"JSON 아님: {text[:100]}")
    data = json.loads(t[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("JSON 객체가 아님")
    return data
