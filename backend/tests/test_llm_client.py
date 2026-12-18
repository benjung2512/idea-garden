import json

import pytest

from app.llm.base import Prompt, Provider, ProviderResult, RateLimitError, TransientError
from app.llm.client import AllProvidersFailed, LLMClient, ModelsConfig

PROMPT = Prompt(prompt_id="concrete", version=1, system="s", user="u")


class Scripted(Provider):
    """호출될 때마다 미리 정한 결과(또는 예외)를 순서대로 돌려준다."""

    def __init__(self, name, script):
        self.name = name
        self.script = list(script)
        self.calls = []

    async def complete(self, model, prompt, json_schema):
        self.calls.append(model)
        item = self.script.pop(0) if self.script else {"question": f"{self.name}?", "reason": "r"}
        if isinstance(item, Exception):
            raise item
        return ProviderResult(json.dumps(item, ensure_ascii=False), 1000, 1000)


def cfg():
    return ModelsConfig(
        tiers={
            "cheap": [{"provider": "gemini", "model": "flash"}, {"provider": "openai", "model": "luna"}],
            "premium": [{"provider": "gemini", "model": "pro"}, {"provider": "openai", "model": "terra"}],
        },
        downgrade={"premium": "cheap"},
        pricing={"luna": (0.10, 0.50), "terra": (1.0, 5.0)},
        paid_providers={"openai"},
        cooldown_sec=60,
    )


def make(gemini, openai, spent=0.0, budget=20.0, now=[1_000_000.0]):
    return LLMClient(
        providers={"gemini": gemini, "openai": openai},
        config=cfg(),
        monthly_budget_usd=budget,
        spent_this_month=lambda _p: spent,
        clock=lambda: now[0],
    )


async def test_gemini_first():
    g, o = Scripted("gemini", []), Scripted("openai", [])
    res = await make(g, o).generate(PROMPT, "cheap")
    assert res.provider == "gemini" and res.cost_estimate == 0
    assert o.calls == []


async def test_429_falls_back_to_openai_and_remembers_block():
    g, o = Scripted("gemini", [RateLimitError("quota")]), Scripted("openai", [])
    client = make(g, o)
    res = await client.generate(PROMPT, "cheap")
    assert res.provider == "openai" and res.model == "luna"
    assert res.cost_estimate == pytest.approx((1000 * 0.10 + 1000 * 0.50) / 1e6)
    # 두 번째 요청은 Gemini를 건너뛴다 (차단 기억)
    await client.generate(PROMPT, "cheap")
    assert g.calls == ["flash"]
    assert len(o.calls) == 2


async def test_cooldown_expires():
    now = [1_000_000.0]
    g, o = Scripted("gemini", [RateLimitError("quota")]), Scripted("openai", [])
    client = make(g, o, now=now)
    await client.generate(PROMPT, "cheap")
    now[0] += 61
    res = await client.generate(PROMPT, "cheap")
    assert res.provider == "gemini"


async def test_daily_429_blocks_until_pacific_midnight():
    now = [1_000_000.0]
    g, o = Scripted("gemini", [RateLimitError("PerDay", daily=True)]), Scripted("openai", [])
    client = make(g, o, now=now)
    await client.generate(PROMPT, "cheap")
    now[0] += 61
    res = await client.generate(PROMPT, "cheap")
    assert res.provider == "openai"


async def test_transient_retries_once_then_next():
    g = Scripted("gemini", [TransientError("500"), TransientError("500")])
    o = Scripted("openai", [])
    res = await make(g, o).generate(PROMPT, "cheap")
    assert g.calls == ["flash", "flash"] and res.provider == "openai"


async def test_transient_retry_succeeds():
    g = Scripted("gemini", [TransientError("500")])
    res = await make(g, Scripted("openai", [])).generate(PROMPT, "cheap")
    assert res.provider == "gemini" and g.calls == ["flash", "flash"]


async def test_budget_cap_stops_openai_and_premium_downgrades():
    g = Scripted("gemini", [RateLimitError("q"), RateLimitError("q")])
    o = Scripted("openai", [])
    with pytest.raises(AllProvidersFailed) as e:
        await make(g, o, spent=20.0).generate(PROMPT, "premium")
    assert o.calls == []
    assert any("강등" in n for n in e.value.notes)


async def test_premium_downgrades_to_cheap_when_premium_fails():
    g = Scripted("gemini", [RateLimitError("q"), RateLimitError("q")])
    o = Scripted("openai", [RateLimitError("insufficient_quota", daily=True, whole_provider=True)])
    with pytest.raises(AllProvidersFailed):
        await make(g, o).generate(PROMPT, "premium")


async def test_invalid_json_moves_on():
    class Bad(Scripted):
        async def complete(self, model, prompt, json_schema):
            self.calls.append(model)
            return ProviderResult("not json")

    res = await make(Bad("gemini", []), Scripted("openai", [])).generate(PROMPT, "cheap")
    assert res.provider == "openai"


async def test_429_blocks_only_that_model():
    """Gemini 무료 한도는 모델마다 따로라서, 한 모델의 429가 다른 모델을 막으면 안 된다."""
    g, o = Scripted("gemini", [RateLimitError("quota")]), Scripted("openai", [])
    client = make(g, o)
    await client.generate(PROMPT, "premium")  # pro 429 → terra
    res = await client.generate(PROMPT, "cheap")
    assert res.provider == "gemini" and res.model == "flash"
    assert g.calls == ["pro", "flash"]


async def test_whole_provider_block_skips_every_model():
    g = Scripted("gemini", [])
    o = Scripted("openai", [RateLimitError("insufficient_quota", daily=True, whole_provider=True)])
    client = make(g, o)
    client._blocked_until["gemini"] = 2e9  # Gemini 막아 두고 OpenAI만 쓰게
    with pytest.raises(AllProvidersFailed):
        await client.generate(PROMPT, "premium")
    assert o.calls == ["terra"]  # luna는 계정 차단으로 건너뜀
