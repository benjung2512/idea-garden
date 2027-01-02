"""짧은 길: 더블 다이아몬드를 넓히고 좁히며 결론까지 간다.

힘든 점을 막 적으면 마인드맵으로(넓히기) → 필요한 것만 골라 풀 문제 하나로(좁히기)
→ 떠오르는 방법을 먼저 적고 SCAMPER로 더(넓히기) → 하나 고르기(좁히기) → 먼저 해 볼 일.
모은 것은 이 주제의 마인드맵 가지다. 문제가 이미 분명하면 힘든 점 모으기는 건너뛴다.

ideas.quick = {
  "picks": {단계: {text, why, source, stale}},  모으는 단계의 text는 골라 둔 것을 " / "로 이은 글
  "options": {단계: [{text, why, angle}]}, "shown": {단계: [글]}, "ids": {만든 기록의 번호},
  "out": [가지 번호],  맵에는 있지만 고르지 않은 가지
  "heads": [가지 번호],  비슷한 생각을 묶은 제목
  "kept": {단계: [{text, source, on}]},  맵을 지워도 모은 것을 잃지 않게 남긴 사본
}
"""
import copy
import re

from app.services.mindmap.parse import sentences

STEPS = ("pain", "problem", "ideas", "solution", "next")
GATHER = ("pain", "ideas")
SHOWN_MAX = 15
_BULLET = re.compile(r"^\s*(?:[-*•·]|\d+[.)])\s+")
SORT_FROM = 4  # 이보다 적으면 묶을 것이 없다
SCAMPER = ("바꾸면", "합치면", "빌려 오면", "키우거나 줄이면", "다르게 쓰면", "없애면", "뒤집으면")


def parts(q: dict | None) -> dict:
    """고쳐 써도 되는 사본. 빠진 칸은 채운다."""
    return {"picks": {}, "options": {}, "shown": {}, "ids": {}, "out": [], "heads": [], "kept": {}, "asks": {}, **copy.deepcopy(q or {})}


def same(a: str, b: str) -> bool:
    return " ".join(a.split()) == " ".join(b.split())


def used(q: dict) -> list[str]:
    """거쳐야 하는 단계. 힘든 점을 모으지 않고 풀 문제를 정했으면 묻지 않는다."""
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
    q["ids"] = {k: v for k, v in q["ids"].items() if k == "hub"} | {"definition": definition_id}
    return q


def asked_on(q: dict, step: str) -> str:
    """질문이 기대는 글. 풀 문제를 바꾸면 전 질문은 쓰지 않는다."""
    return q["picks"].get("problem", {}).get("text", "") if step == "ideas" else ""


def with_ask(q: dict | None, step: str, made: dict) -> dict:
    """모으는 화면에 띄울, 이 주제에 맞춘 질문."""
    q = parts(q)
    q["asks"][step] = {"on": asked_on(q, step), "ask": made["ask"], "hints": made.get("hints", [])}
    return q


def ask_of(q: dict, step: str) -> dict:
    a = q["asks"].get(step)
    return {"ask": a["ask"], "hints": a["hints"]} if a and a["on"] == asked_on(q, step) else {"ask": "", "hints": []}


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
        out.append({"text": text, "why": " ".join(str(o.get("why") or "").split())[:100], "angle": " ".join(str(o.get("angle") or "").split())[:12]})
    return out[:3]


def angles(q: dict, step: str) -> list[str]:
    """이번에 쓸 SCAMPER 관점 셋. 더 받을 때마다 다음 것으로 넘어간다."""
    start = len(q["shown"].get(step, [])) % len(SCAMPER)
    return [SCAMPER[(start + i) % len(SCAMPER)] for i in range(3)]


def bare(s: str) -> str:
    return re.sub(r"\W", "", s)


def thoughts(text: str) -> list[str]:
    """막 적은 글을 줄과 문장으로 나눈다."""
    out = []
    for line in text.splitlines():
        for s in sentences(_BULLET.sub("", line)):
            s = " ".join(s.split())
            if bare(s) and not any(same(s, o) for o in out):
                out.append(s)
    return out


def sort(data: dict, text: str) -> list[tuple[str, list[str]]]:
    """AI가 나눈 묶음. 사용자가 쓰지 않은 말은 버리고, AI가 빠뜨린 생각은 제목 없이 붙인다."""
    whole, groups, taken = bare(text), [], []
    clean = lambda s: " ".join(_BULLET.sub("", s).split())  # noqa: E731
    for g in data.get("groups") or []:
        if not isinstance(g, dict):
            continue
        items = []
        for i in g.get("items") or []:
            if isinstance(i, str) and bare(i) and bare(i) in whole and bare(i) not in taken:
                items.append(clean(i))
                taken.append(bare(i))
        if items:
            title = " ".join(str(g.get("title") or "").split())[:30]
            groups.append((title if len(items) > 1 else "", items))
    left = [t for t in thoughts(text) if not any(k in bare(t) or bare(t) in k for k in taken)]
    return groups + ([("", left)] if left else [])


def gathered(q: dict, step: str, texts: list[str]) -> None:
    """모은 것이 바뀌었다. 이미 마친 단계면 다시 볼 것으로 표시한다."""
    was = q["picks"].get(step)
    if was and not same(was["text"], " / ".join(texts)):
        was["stale"] = True
