"""Gemini API 어댑터 (REST generateContent)."""
import httpx

from app.llm.base import (
    Prompt,
    Provider,
    ProviderError,
    ProviderResult,
    RateLimitError,
    TransientError,
)

BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"


class GeminiProvider(Provider):
    name = "gemini"

    def __init__(self, api_key: str, timeout: float = 30.0, client: httpx.AsyncClient | None = None):
        self.api_key = api_key
        self.timeout = timeout
        self._client = client

    async def complete(self, model: str, prompt: Prompt, json_schema: dict | None) -> ProviderResult:
        if not self.api_key:
            raise ProviderError("GEMINI_API_KEY가 비어 있음")
        gen_config: dict = {
            "responseMimeType": "application/json",
            "temperature": prompt.temperature,
        }
        if json_schema:
            gen_config["responseJsonSchema"] = json_schema
        body = {
            "systemInstruction": {"parts": [{"text": prompt.system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt.user}]}],
            "generationConfig": gen_config,
        }
        url = f"{BASE_URL}/{model}:generateContent"
        headers = {"x-goog-api-key": self.api_key}
        try:
            if self._client:
                r = await self._client.post(url, json=body, headers=headers, timeout=self.timeout)
            else:
                async with httpx.AsyncClient() as c:
                    r = await c.post(url, json=body, headers=headers, timeout=self.timeout)
        except (httpx.TimeoutException, httpx.TransportError) as e:
            raise TransientError(f"gemini 연결 실패: {e}") from e

        if r.status_code == 429:
            # 일일 한도면 quotaId에 PerDay가 들어 있다. 분당 한도면 짧게 쉬었다가 다시 쓴다.
            raise RateLimitError(r.text[:500], daily="PerDay" in r.text)
        if r.status_code >= 500:
            raise TransientError(f"gemini {r.status_code}: {r.text[:300]}")
        if r.status_code >= 400:
            raise ProviderError(f"gemini {r.status_code}: {r.text[:300]}")

        data = r.json()
        try:
            parts = data["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts)
        except (KeyError, IndexError) as e:
            raise ProviderError(f"gemini 응답 형식 오류: {str(data)[:300]}") from e
        usage = data.get("usageMetadata", {})
        return ProviderResult(
            text=text,
            tokens_in=usage.get("promptTokenCount", 0),
            tokens_out=usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0),
        )
