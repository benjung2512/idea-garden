"""가지를 눌렀을 때 보여 줄 세부 내용: 핵심 내용 한 문장, 세부 아이디어 몇 개, 원문 한 마디.

AI가 정리해 둔 것이 있으면 그것을, 없으면 원문에서 그대로 고른 것을 보여 준다. AI에는 가지마다 줄인 문장 몇 개만 보낸다.
"""
import re

from app.services.mindmap.keywords import _bigrams, _counts_right, gist, hide_private
from app.services.mindmap.parse import Node, name_of, sentences
from app.services.mindmap.words import analyze, ends_like_sentence

POINTS = 4
CORE_MAX = 90
POINT_MAX = 45
_LINES = 8  # 가지 하나에서 AI에게 보여 줄 줄 수


_LABEL = re.compile(r"^[^:.]{1,20}: ")


def _same(a: str, b: str) -> bool:
    return a.strip(" .\"'") == b.strip(" .\"'")


def _is_sentence(s: str) -> bool:
    return s.endswith((".", "?", "!")) or ends_like_sentence(s)


def _read(note: str) -> tuple[list[str], list[str]]:
    """(문장들, 접어 넣은 가지의 이름들)."""
    said, names = [], []
    rows = [r for r in note.split("\n") if r.strip()]
    top = min((len(r) - len(r.lstrip()) for r in rows if r.lstrip().startswith("- ")), default=0)
    for r in rows:
        text = r.strip()
        if text.startswith("- "):
            if len(r) - len(r.lstrip()) == top:
                names.append(text[2:].strip())
        else:
            said += sentences(text)
    return said, names


def from_note(title: str, note: str | None) -> tuple[str | None, list[str]]:
    """AI 없이: 첫 문장이 핵심 내용, 접어 넣은 가지 이름이나 그다음 문장들이 세부 아이디어."""
    said, names = _read(note or "")
    full = [s for s in said if _is_sentence(s)]
    core = _LABEL.sub("", full[0]) if full else None  # 표에서 온 "어려움: …"
    rest = names or [name_of(s) for s in full[1:]]
    points = [p for p in dict.fromkeys(rest) if p and not _same(p, title) and not (core and _same(p, core))]
    return core, points[:POINTS]


def quote(note: str | None, core: str | None, points: list[str]) -> str | None:
    """정리한 말의 바탕이 된 원문 한 마디. 핵심 내용이 원문 그대로면 되풀이하지 않는다."""
    about = _bigrams(" ".join([core or "", *points]))
    full = [s for s in _read(note or "")[0] if _is_sentence(s)]
    if not full or core and any(_same(s, core) for s in full):
        return None
    return max(full, key=lambda s: len(_bigrams(s) & about) / (len(_bigrams(s)) + 8))


def outline(nodes: list[tuple[str, str]]) -> str:
    return "\n".join(f"[{i}] " + " / ".join(gist(Node(title, units=[note]), _LINES)) for i, (title, note) in enumerate(nodes, start=1))


def check(data: dict) -> str | None:
    return None if isinstance(data.get("branches"), list) and data["branches"] else "branches 없음"


_CONTENT = {"NNG", "NNP", "NR", "SL", "SN", "VV", "VA", "XR", "MAG"}


def _stems(text: str) -> set[str]:
    """뜻을 지닌 낱말의 줄기. "남은"과 "남는다"가 같은 낱말로 견주어지게 한다."""
    words = [w for line in text.split("\n") for w in analyze(line)]
    return {m.form for w in words for m in w.morphs if m.tag in _CONTENT} or {w.text[:2] for w in words}


def _grounded(text: object, source: str, most: int) -> str | None:
    """원문에 있는 말과 숫자로 된 것만."""
    if not isinstance(text, str):
        return None
    t = " ".join(text.split()).strip(" -•\"“”")
    if not 2 <= len(t) <= most or not _counts_right(t, source):
        return None
    stems = _stems(t)
    known = _stems(source)
    return t if sum(s in known or len(s) > 1 and s in source for s in stems) >= len(stems) * 0.6 else None


def tidy(data: dict, nodes: list[tuple[str, str]]) -> list[tuple[str, list[str]]]:
    """AI의 답 → 가지마다 (핵심 내용, 세부 아이디어). 못 쓸 것은 원문에서 고른 것으로 채운다."""
    by_id = {str(b["id"]): b for b in data["branches"] if isinstance(b, dict) and "id" in b}
    out = []
    for i, (title, note) in enumerate(nodes, start=1):
        b = by_id.get(str(i), {})
        core, points = from_note(title, note)
        source = hide_private(f"{title}\n{note}")
        said = b.get("points") if isinstance(b.get("points"), list) else []
        good = [p for p in dict.fromkeys(_grounded(x, source, POINT_MAX) for x in said) if p and not _same(p, title)]
        out.append((_grounded(b.get("core"), source, CORE_MAX) or core or "", good[:POINTS] or points))
    return out
