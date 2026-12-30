"""OpenAI API 어댑터 (Gemini 무료 한도 초과 시 유료 폴백)."""
import httpx

from app.llm.base import (
    Prompt,
    Provider,
    ProviderError,
    ProviderResult,
    RateLimitError,
    TransientError,
)

URL = "https://api.openai.com/v1/chat/completions"


class OpenAIProvider(Provider):
    name = "openai"

    def __init__(self, api_key: str, timeout: float = 30.0, client: httpx.AsyncClient | None = None):
        self.api_key = api_key
        self.timeout = timeout
        self._client = client

    async def complete(self, model: str, prompt: Prompt, json_schema: dict | None) -> ProviderResult:
        if not self.api_key:
            raise ProviderError("OPENAI_API_KEY가 비어 있음")
        body: dict = {
            "model": model,
            "store": False,  # OpenAI 쪽에 대화를 남겨 두지 않는다 (오남용 감시 기록 최대 30일은 별도)
            "messages": [
                {"role": "system", "content": prompt.system},
                {"role": "user", "content": prompt.user},
            ],
        }
        if prompt.effort:
            body["reasoning_effort"] = prompt.effort
        if json_schema:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": prompt.prompt_id, "schema": json_schema},
            }
        else:
            body["response_format"] = {"type": "json_object"}
        timeout = prompt.timeout or self.timeout
        headers = {"Authorization": f"Bearer {self.api_key}"}
        try:
            if self._client:
                r = await self._client.post(URL, json=body, headers=headers, timeout=timeout)
            else:
                async with httpx.AsyncClient() as c:
                    r = await c.post(URL, json=body, headers=headers, timeout=timeout)
        except (httpx.TimeoutException, httpx.TransportError) as e:
            raise TransientError(f"openai 연결 실패: {e}") from e

        if r.status_code == 429:
            # 충전액 소진·지출 상한은 기다려도 풀리지 않는다
            no_credit = any(c in r.text for c in ("insufficient_quota", "credit_balance_exhausted", "spend_limit_exceeded", "usage_limit_exceeded"))
            raise RateLimitError(r.text[:500], daily=no_credit, whole_provider=no_credit)
        if r.status_code >= 500:
            raise TransientError(f"openai {r.status_code}: {r.text[:300]}")
        if r.status_code >= 400:
            raise ProviderError(f"openai {r.status_code}: {r.text[:300]}")

        data = r.json()
        try:
            text = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError) as e:
            raise ProviderError(f"openai 응답 형식 오류: {str(data)[:300]}") from e
        usage = data.get("usage", {})
        return ProviderResult(
            text=text,
            tokens_in=usage.get("prompt_tokens", 0),
            tokens_out=usage.get("completion_tokens", 0),
        )
