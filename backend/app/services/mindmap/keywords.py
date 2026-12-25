"""가지 이름 → 핵심 키워드.

build.py가 임베딩으로 묶어 놓은 가지마다, 범용 AI가 짧은 키워드를 하나씩 붙이고 덜 중요한 가지를 골라낸다.
AI에는 원문 전체가 아니라 가지마다 줄인 문장 몇 개만 보낸다. AI가 이름을 못 붙인 가지는 원문에서 줄인 이름을 그대로 쓴다.
"""
import re

from app.services.mindmap.parse import Node, is_empty_name, name_of
from app.services.mindmap.words import ends_like_sentence

KEYWORD_MAX = 20
GIST_LINES = 6  # 가지 하나에서 AI에게 보여 줄 문장 수
KEEP_MIN = 2  # 덜 중요하다고 해도 큰 가지마다 이만큼은 남긴다

_PRIVATE = [
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "(이메일)"),
    (re.compile(r"(?:https?://|www\.)\S+"), "(주소)"),
    (re.compile(r"(?<!\d)\d{6}[- ]?[1-4]\d{6}(?!\d)"), "(번호)"),
    (re.compile(r"(?<!\d)(?:\+82[- ]?|0)\d{1,2}[-. ]?\d{3,4}[-. ]?\d{4}(?!\d)"), "(전화번호)"),
]


def hide_private(text: str) -> str:
    for pattern, label in _PRIVATE:
        text = pattern.sub(label, text)
    return text


def _lines(n: Node) -> list[str]:
    return [u.strip(" -\t") for unit in n.units for u in unit.split("\n") if u.strip(" -\t")]


def gist(n: Node) -> list[str]:
    """가지 하나를 알 만한 짧은 문장들: 지금 이름 + 근거에서 고르게 뽑은 몇 줄."""
    lines = _lines(n)
    step = max(1, -(-len(lines) // (GIST_LINES - 1)))
    picked = [n.title, *(name_of(u) for u in lines[::step])]
    return list(dict.fromkeys(hide_private(p) for p in picked if p))[:GIST_LINES]


def branches(root: Node) -> dict[str, Node]:
    """AI와 주고받을 번호 → 가지. 큰 가지는 "1", 작은 가지는 "1-2"."""
    out: dict[str, Node] = {}
    for i, main in enumerate(root.children, start=1):
        out[str(i)] = main
        for j, sub in enumerate(main.children, start=1):
            out[f"{i}-{j}"] = sub
    return out


def outline(root: Node) -> str:
    return "\n".join(
        f"{'  ' if '-' in key else ''}[{key}] " + " / ".join(gist(n) if "-" in key or not n.children else [hide_private(n.title)])
        for key, n in branches(root).items()
    )


def _bigrams(s: str) -> set[str]:
    s = re.sub(r"[^0-9A-Za-z가-힣]", "", s).lower()
    return {s[i : i + 2] for i in range(len(s) - 1)}


def _usable(keyword: object, n: Node) -> str | None:
    """짧고, 원문에 있는 말로 된 키워드만 받는다."""
    if not isinstance(keyword, str):
        return None
    k = re.sub(r"\s+", " ", keyword).strip(" .,!\"'“”‘’[]")
    if not 2 <= len(k) <= KEYWORD_MAX or ends_like_sentence(k) or is_empty_name(k):
        return None
    source = _bigrams(" ".join([n.title, *_lines(n), *(t for c in n.children for t in (c.title, *_lines(c)))]))
    words = _bigrams(k)
    return k if words and len(words & source) * 2 >= len(words) else None


def check(data: dict) -> str | None:
    """문제가 있으면 이유. 가지 하나하나는 apply에서 살핀다."""
    return None if isinstance(data.get("branches"), list) and data["branches"] else "branches 없음"


def apply(root: Node, data: dict) -> int:
    """AI가 붙인 키워드를 가지에 옮긴다. 원래 문장은 근거로 남긴다. 이름을 바꾼 가지 수를 돌려준다."""
    by_key = branches(root)
    used = {n.title for n in by_key.values()}
    minor: set[int] = set()
    renamed = 0
    for item in data["branches"]:
        n = by_key.get(str(item.get("id", ""))) if isinstance(item, dict) else None
        if n is None:
            continue
        if item.get("important") is False:
            minor.add(id(n))
        keyword = _usable(item.get("keyword"), n)
        if keyword and keyword not in used:
            used.add(keyword)
            if not any(n.title in line for line in _lines(n)):
                n.units = ["\n".join([n.title, *n.units])]
            n.title = keyword
            renamed += 1
    for main in root.children:
        kept = [c for c in main.children if id(c) not in minor]
        if len(kept) < KEEP_MIN:
            continue
        gone = [c for c in main.children if id(c) in minor]  # 지우지 않고 큰 가지의 근거로 옮긴다
        if gone:
            main.units = ["\n".join([*main.units, *(line for c in gone for line in [c.title, *c.units])])]
            main.children = kept
    return renamed
