"""키 없이 로컬에서 흐름을 돌려 볼 때 쓰는 가짜 제공사 (LLM_MODE=fake)."""
import json
import random

from app.llm.base import Prompt, Provider, ProviderResult

_QUESTIONS = {
    "concrete": "그 불편함을 마지막으로 겪은 건 언제, 어디에서였나요?",
    "revert": "이 아이디어를 떠올리게 한 불편한 순간은 어떤 장면이었나요?",
    "5whys": "왜 그게 문제라고 느껴졌을까요?",
}


class FakeProvider(Provider):
    name = "fake"

    async def complete(self, model: str, prompt: Prompt, json_schema: dict | None) -> ProviderResult:
        pid = prompt.prompt_id
        if pid == "solution_detect":
            is_solution = any(k in prompt.user for k in ("앱", "만들", "서비스", "기능", "하면 좋겠"))
            out = {"is_solution_form": is_solution, "reason": "가짜 판별"}
        elif pid == "revert":
            out = {
                "question": _QUESTIONS["revert"],
                "reason": "해결책보다 불편함을 먼저 보기 위해",
                "suggestion": "(가짜) 무언가를 할 때 불편하다",
            }
        else:
            q = _QUESTIONS.get(pid, "조금 더 구체적으로 말해 줄래요?")
            if pid == "5whys":
                q = f"{q} ({random.randint(1, 999)})"
            out = {"question": q, "reason": "가짜 응답"}
        return ProviderResult(text=json.dumps(out, ensure_ascii=False), tokens_in=10, tokens_out=10)
