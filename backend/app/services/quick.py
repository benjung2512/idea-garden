"""짧은 길: 더블 다이아몬드의 네 단계마다 하나씩 골라 결론까지 간다.

어려움(문제 찾기) → 풀 문제(문제 정하기) → 해결책(해결책 만들기) → 먼저 해 볼 일(해결책 확인하기).
문제가 이미 분명하면 어려움은 건너뛴다.

ideas.quick = {"picks": {단계: {text, why, source, stale}}, "options": {단계: [{text, why}]}, "shown": {단계: [글]}, "ids": {만든 기록의 번호}}
"""
import copy
import re

STEPS = ("pain", "problem", "solution", "next")
SHOWN_MAX = 15


def parts(q: dict | None) -> dict:
    """고쳐 써도 되는 사본. 빠진 칸은 채운다."""
    return {"picks": {}, "options": {}, "shown": {}, "ids": {}, **copy.deepcopy(q or {})}


def same(a: str, b: str) -> bool:
    return " ".join(a.split()) == " ".join(b.split())


def used(q: dict) -> list[str]:
    """거쳐야 하는 단계. 어려움을 고르지 않고 풀 문제를 정했으면 어려움은 묻지 않는다."""
    return [s for s in STEPS if s != "pain" or "pain" in q["picks"] or "problem" not in q["picks"]]


def now(q: dict) -> str | None:
    return next((s for s in used(q) if s not in q["picks"] or q["picks"][s].get("stale")), None)


def put(q: dict | None, step: str, text: str) -> dict:
    """한 단계를 고른다. 앞 단계를 바꾸면 뒤에서 고른 것은 지우지 않고 다시 볼 것으로 표시한다."""
    q = parts(q)
    text = " ".join(text.split())
    was = q["picks"].get(step)
    hit = next((o for o in q["options"].get(step, []) if same(o["text"], text)), None)
    if was and same(was["text"], text):
        q["picks"][step] = {**was, "stale": False}
        return q
    q["picks"][step] = {"text": text, "why": hit["why"] if hit else "", "source": "ai" if hit else "user", "stale": False}
    for later in STEPS[STEPS.index(step) + 1:]:
        q["options"].pop(later, None)
        q["shown"].pop(later, None)
        if later in q["picks"]:
            q["picks"][later]["stale"] = True
    return q


def with_problem(q: dict | None, hmw: str, definition_id: int) -> dict:
    """마인드맵이나 회의에서 풀 문제를 정하고 왔다."""
    q = put(q, "problem", hmw)
    q["ids"] = {k: v for k, v in q["ids"].items() if k == "pain"} | {"definition": definition_id}
    return q


def before(q: dict, step: str) -> dict:
    """이 단계의 추천이 기대는 앞 선택들."""
    return {s: q["picks"][s]["text"] for s in STEPS[: STEPS.index(step)] if s in q["picks"]}


def options(data: dict, shown: list[str]) -> list[dict]:
    """고를 수 있는 추천만. 이미 보여 준 것과 같은 말은 뺀다."""
    out, seen = [], {re.sub(r"\W", "", s) for s in shown}
    for o in data.get("options") or []:
        if not isinstance(o, dict) or not isinstance(o.get("text"), str):
            continue
        text = " ".join(o["text"].split())[:200]
        key = re.sub(r"\W", "", text)
        if not key or key in seen:
            continue
        seen.add(key)
        out.append({"text": text, "why": " ".join(str(o.get("why") or "").split())[:100]})
    return out[:3]
