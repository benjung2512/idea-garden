import json

import httpx
import pytest

from app.llm.base import Prompt, RateLimitError, TransientError
from app.llm.gemini import GeminiProvider
from app.llm.openai_provider import OpenAIProvider

P = Prompt(prompt_id="concrete", version=1, system="sys", user="usr")


def client_with(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_gemini_request_and_parse():
    seen = {}

    def handler(req):
        seen["url"] = str(req.url)
        seen["key"] = req.headers["x-goog-api-key"]
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, json={
            "candidates": [{"content": {"parts": [{"text": '{"question":"언제?","reason":"r"}'}]}}],
            "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 5},
        })

    res = await GeminiProvider("k", client=client_with(handler)).complete("gemini-3.6-flash", P, {"type": "object"})
    assert seen["url"].endswith("/models/gemini-3.6-flash:generateContent")
    assert seen["key"] == "k"
    assert seen["body"]["systemInstruction"]["parts"][0]["text"] == "sys"
    assert seen["body"]["generationConfig"]["responseMimeType"] == "application/json"
    assert res.tokens_in == 12 and res.tokens_out == 5 and "언제" in res.text


@pytest.mark.parametrize("body,daily", [
    ('{"error":{"details":[{"violations":[{"quotaId":"GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}]}}', True),
    ('{"error":{"details":[{"violations":[{"quotaId":"GenerateRequestsPerMinutePerProjectPerModel-FreeTier"}]}]}}', False),
])
async def test_gemini_429(body, daily):
    p = GeminiProvider("k", client=client_with(lambda r: httpx.Response(429, text=body)))
    with pytest.raises(RateLimitError) as e:
        await p.complete("m", P, None)
    assert e.value.daily is daily


async def test_gemini_5xx_is_transient():
    p = GeminiProvider("k", client=client_with(lambda r: httpx.Response(503, text="x")))
    with pytest.raises(TransientError):
        await p.complete("m", P, None)


async def test_openai_request_and_parse():
    seen = {}

    def handler(req):
        seen["auth"] = req.headers["authorization"]
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, json={
            "choices": [{"message": {"content": '{"question":"q?","reason":"r"}'}}],
            "usage": {"prompt_tokens": 7, "completion_tokens": 3},
        })

    res = await OpenAIProvider("sk", client=client_with(handler)).complete("gpt-6-luna", P, {"type": "object"})
    assert seen["auth"] == "Bearer sk"
    assert seen["body"]["model"] == "gpt-6-luna"
    assert seen["body"]["response_format"]["type"] == "json_schema"
    assert res.tokens_in == 7


async def test_missing_key_is_error():
    from app.llm.base import ProviderError
    with pytest.raises(ProviderError):
        await GeminiProvider("").complete("m", P, None)
