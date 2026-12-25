"""가지 이름 → 핵심 키워드.

build.py가 임베딩으로 묶어 놓은 가지마다, 범용 AI가 짧은 키워드를 하나씩 붙이고 덜 중요한 가지를 골라낸다.
AI에는 원문 전체가 아니라 가지마다 줄인 문장 몇 개만 보낸다. AI가 이름을 못 붙인 가지는 원문에서 줄인 이름을 그대로 쓴다.
"""
import re

from app.services.mindmap.parse import Node, is_empty_name, name_of
from app.services.mindmap.words import ends_like_sentence

KEYWORD_MAX = 20
GIST_LINES = 6  # 가지 하나에서 AI에게 보여 줄 문장 수
MAIN_LINES = 4  # 작은 가지가 있는 큰 가지는 바로 딸린 글(장 머리말 등)만 조금 보여 준다
MANY_MAINS = 7  # 큰 가지가 이보다 많으면 덜 중요한 큰 가지는 하나로 접는다
FOCUS_MOST = 5  # 고를 중점 수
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


_HEAD = re.compile(r"[^:]{1,20}: ")  # 표의 머리글: "우리: …"


def _points(n: Node) -> list[str]:
    """근거를 "이름: 내용" 줄로. 묶인 가지는 이름마다 첫 내용 하나씩. 이름만으로는 AI가 알맹이를 볼 수 없다."""
    raw = [u for unit in n.units for u in unit.split("\n") if u.strip(" -\t")]
    top = next((len(u) - len(u.lstrip()) for u in raw if u.lstrip().startswith("- ")), None)
    out: list[str] = []
    name, told, heads = "", True, set()
    for u in raw:
        text = u.strip(" -\t")
        if top is not None and u.startswith(" " * top + "- "):
            if not told:
                out.append(name)
            name, told, heads = text, False, set()
        elif u.lstrip().startswith("- "):
            continue  # 더 깊은 이름
        elif not name:
            out.append(text)
        elif not told:
            out.append(f"{name}: {text}")
            told, heads = True, {m.group() if (m := _HEAD.match(text)) else ""}
        elif (m := _HEAD.match(text)) and "" not in heads and len(heads) == 1 and m.group() not in heads:
            # 견주는 표의 줄이면 다음 칸도 보여 준다. 한쪽만 보면 경쟁사 이야기를 내 것으로 읽는다
            out[-1] += f" ↔ {text}"
            heads.add(m.group())
    return out if told else [*out, name]


def _short(point: str) -> str:
    """이름은 두고 내용만 줄인다."""
    name, sep, text = point.partition(": ")
    return f"{name}: " + " ↔ ".join(name_of(t) for t in text.split(" ↔ ")) if sep and len(name) <= 30 else name_of(point)


def gist(n: Node, most: int = GIST_LINES) -> list[str]:
    """가지 하나를 알 만한 짧은 문장들: 지금 이름 + 근거에서 고르게 뽑은 몇 줄."""
    lines = _points(n)
    step = max(1, -(-len(lines) // (most - 1)))
    picked = [n.title, *(_short(u) for u in lines[::step])]
    return list(dict.fromkeys(hide_private(p) for p in picked if p))[:most]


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
        f"{'  ' if '-' in key else ''}[{key}] " + " / ".join(gist(n, MAIN_LINES if n.children else GIST_LINES))
        for key, n in branches(root).items()
    )


def _bigrams(s: str) -> set[str]:
    s = re.sub(r"[^0-9A-Za-z가-힣]", "", s).lower()
    return {s[i : i + 2] for i in range(len(s) - 1)}


_COUNT = re.compile(r"(\d[\d,.]*\s*[가-힣A-Za-z%]*)\s*([가-힣A-Za-z]{2})?")


def _counts_right(keyword: str, source: str) -> bool:
    """숫자가 원문과 같은 것을 세는가. "4단계 분류"와 "굽기 순환"이 있는 글에서 "4단계 굽기 순환"을 지어내지 않게 한다."""
    for m in _COUNT.finditer(keyword):
        at = [s.end() for s in re.finditer(rf"(?<!\d){re.escape(m.group(1).strip())}", source)]
        if not at or m.group(2) and not any(m.group(2) in source[i : i + 12] for i in at):
            return False
    return True


def _everything(n: Node) -> list[str]:
    return [n.title, *_lines(n), *(t for c in n.children for t in _everything(c))]


def _usable(keyword: object, n: Node) -> str | None:
    """짧고, 원문에 있는 말로 된 키워드만 받는다."""
    if not isinstance(keyword, str):
        return None
    k = re.sub(r"\s+", " ", keyword).strip(" .,!\"'“”‘’[]")
    if not 2 <= len(k) <= KEYWORD_MAX or ends_like_sentence(k) or is_empty_name(k):
        return None
    text = "\n".join(_everything(n))
    if not _counts_right(k, text):
        return None
    source, words = _bigrams(text), _bigrams(k)
    return k if words and len(words & source) * 2 >= len(words) else None


def check(data: dict) -> str | None:
    """문제가 있으면 이유. 가지 하나하나는 apply에서 살핀다."""
    return None if isinstance(data.get("branches"), list) and data["branches"] else "branches 없음"


def check_focuses(data: dict) -> str | None:
    return None if isinstance(data.get("focuses"), list) and data["focuses"] else "focuses 없음"


def focuses(root: Node, data: dict | None, near: list[list[int]]) -> list[dict]:
    """사용자가 고를 큰 중점들: 이름과 거기에 드는 큰 가지 번호. near는 AI가 못 했을 때 쓸, 이웃끼리 묶은 큰 가지 순서들."""
    names = {str(i): n.title for i, n in enumerate(root.children, start=1)}
    out: list[tuple[str, list[str]]] = []
    left = set(names)
    for item in (data or {}).get("focuses", []):
        if not isinstance(item, dict) or not isinstance(item.get("label"), str) or not isinstance(item.get("ids"), list):
            continue
        label = re.sub(r"\s+", " ", item["label"]).strip(" .,!\"'“”‘’[]")
        ids = [i for i in names if i in left and i in set(map(str, item["ids"]))]
        if ids and 2 <= len(label) <= KEYWORD_MAX and not is_empty_name(label) and label not in dict(out):
            out.append((label, ids))
            left -= set(ids)
    if not 2 <= len(out) <= FOCUS_MOST:
        out = [(" · ".join(names[str(i)] for i in part), [str(i) for i in part]) for part in near]
    if len(out) < 2:
        return []  # 고를 것이 없다
    return [
        {"label": label, "about": about if (about := " · ".join(names[i] for i in ids)) != label else None, "ids": ids}
        for label, ids in out
    ]


def _fold(main: Node, gone: list[Node]) -> None:
    """작은 가지를 지우지 않고 큰 가지의 근거로 옮긴다."""
    if gone:
        main.units = ["\n".join([*main.units, *(line for c in gone for line in [c.title, *c.units])])]
        main.children = [c for c in main.children if not any(c is g for g in gone)]


def look_at(root: Node, ids: list[str]) -> bool:
    """고른 중점에 드는 큰 가지만 펼쳐 두고 나머지는 하나로 접는다. 접은 것이 있으면 True."""
    picked = [main for i, main in enumerate(root.children, start=1) if str(i) in ids]
    if not picked or len(picked) == len(root.children):
        return False
    for main in root.children:
        if not any(main is p for p in picked):
            _fold(main, main.children)
    return True


def apply(root: Node, data: dict, focused: bool = False) -> int:
    """AI가 붙인 키워드를 가지에 옮긴다. 원래 문장은 근거로 남긴다. 이름을 바꾼 가지 수를 돌려준다.

    큰 가지가 많으면 덜 중요한 큰 가지는 작은 가지를 접어 하나로 남긴다. 거의 다 덜 중요하다고 하거나,
    사용자가 중점을 골라 이미 접었으면(focused) 접지 않는다.
    """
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
    matter = sum(id(main) not in minor for main in root.children)
    fold = not focused and len(root.children) > MANY_MAINS and matter >= 3
    for main in root.children:
        gone = [c for c in main.children if id(c) in minor]
        if fold and id(main) in minor:
            _fold(main, main.children)
        elif len(main.children) - len(gone) >= KEEP_MIN:
            _fold(main, gone)
    return renamed
