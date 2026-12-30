"""LLM 제공사 공통 인터페이스.

서비스 코드는 `LLMClient.generate(prompt, tier, json_schema)` 하나만 쓴다 (client.py).
새 제공사를 붙일 때는 `Provider`를 구현한 어댑터 파일 하나와 config/models.yaml 설정만 추가한다.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field


class ProviderError(Exception):
    """복구 불가 오류 (잘못된 키, 잘못된 요청 등). 다음 제공사로 넘어간다."""


class RateLimitError(ProviderError):
    """429. `daily=True`면 일일 한도 소진으로 보고 다음 리셋까지 건너뛴다.

    한도는 보통 모델마다 따로라서 그 모델만 막는다. 계정 전체가 막힌 경우
    (OpenAI 크레딧 소진 등)는 `whole_provider=True`로 제공사 전체를 막는다.
    """

    def __init__(self, message: str = "", daily: bool = False, whole_provider: bool = False):
        super().__init__(message)
        self.daily = daily
        self.whole_provider = whole_provider


class TransientError(ProviderError):
    """5xx·시간 초과. 한 번 재시도 후 다음 제공사로 넘어간다."""


@dataclass
class Prompt:
    """조립이 끝난 프롬프트."""

    prompt_id: str
    version: int
    system: str
    user: str
    temperature: float = 0.7
    effort: str | None = None  # 답하기 전에 생각하는 정도. 없으면 모델 기본값
    timeout: float | None = None  # 초. 없으면 제공사 기본값


@dataclass
class ProviderResult:
    text: str
    tokens_in: int = 0
    tokens_out: int = 0


@dataclass
class LLMResponse:
    data: dict
    provider: str
    model: str
    tokens_in: int = 0
    tokens_out: int = 0
    cost_estimate: float = 0.0
    route_notes: list[str] = field(default_factory=list)


class Provider(ABC):
    name: str

    @abstractmethod
    async def complete(
        self, model: str, prompt: Prompt, json_schema: dict | None
    ) -> ProviderResult: ...
