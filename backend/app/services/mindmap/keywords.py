"""가지 이름 → 핵심 키워드.

build.py가 임베딩으로 묶어 놓은 가지마다, 범용 AI가 짧은 키워드를 하나씩 붙이고 덜 중요한 가지를 골라낸다.
AI에는 원문 전체가 아니라 가지마다 줄인 문장 몇 개만 보낸다. AI가 이름을 못 붙인 가지는 원문에서 줄인 이름을 그대로 쓴다.
"""
import re

from app.services.mindmap.build import pack
from app.services.mindmap.parse import Node, condense, is_empty_name, name_of
from app.services.mindmap.words import ends_like_sentence

KEYWORD_MAX = 20
TOPIC_MAX = 30
ABOUT_MAX = 80  # 중점 아래에 작게 보여 줄 가지 이름들
GIST_LINES = 6  # 가지 하나에서 AI에게 보여 줄 문장 수
MAIN_LINES = 4  # 작은 가지가 있는 큰 가지는 바로 딸린 글(장 머리말 등)만 조금 보여 준다
FOCUS_MOST = 5  # 고를 중점 수
KEEP_MIN = 2  # 덜 중요하다고 해도 위 가지마다 이만큼은 남긴다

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
    """AI와 주고받을 번호 → 가지. 큰 가지는 "1", 그 아래는 "1-2", 또 그 아래는 "1-2-1"."""
    out: dict[str, Node] = {}

    def add(n: Node, above: str):
        for i, c in enumerate(n.children, start=1):
            out[f"{above}{i}"] = c
            add(c, f"{above}{i}-")

    add(root, "")
    return out


def outline(root: Node, only: set[str] | None = None) -> str:
    return "\n".join(
        f"{'  ' * key.count('-')}[{key}] " + " / ".join(gist(n, MAIN_LINES if n.children else GIST_LINES))
        for key, n in branches(root).items()
        if only is None or key in only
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


def _usable(keyword: object, n: Node, most: int = KEYWORD_MAX, heard: str = "", by_word: bool = False) -> str | None:
    """짧고, 원문에 있는 말로 된 키워드만 받는다.

    by_word: 문장을 이름말로 바꾸면 말끝이 달라지므로("버려진다" → "버리는") 낱말의 앞머리로 견준다.
    heard: 녹음을 옮긴 글 전체. 잘못 들은 낱말을 바로잡으면 원문과 글자가 달라지므로 덜 엄하게 견준다.
    """
    if not isinstance(keyword, str):
        return None
    k = re.sub(r"\s+", " ", keyword).strip(" .,!\"'“”‘’[]")
    if not 2 <= len(k) <= most or ends_like_sentence(k) or is_empty_name(k):
        return None
    text = "\n".join(_everything(n))
    if not _counts_right(k, text):
        return None
    source, words = _bigrams(text), _bigrams(k)
    if words & _bigrams(heard):
        return k
    if by_word:
        heads = [w[:2] for w in k.split()]
        return k if sum(h in text for h in heads) * 2 >= len(heads) else None
    return k if words and len(words & source) * 2 >= len(words) else None


def check(data: dict) -> str | None:
    """문제가 있으면 이유. 가지 하나하나는 apply에서 살핀다."""
    return None if isinstance(data.get("branches"), list) and data["branches"] else "branches 없음"


def check_focuses(data: dict) -> str | None:
    return None if isinstance(data.get("focuses"), list) and data["focuses"] else "focuses 없음"


_SUMMARY = re.compile(r"(?:요약|개요|초록|머리말|들어가며|summary|abstract|overview)$", re.IGNORECASE)


def _chapters(root: Node) -> dict[str, Node]:
    """중점으로 묶을 큰 가지들. 장이 많은 문서의 맨 앞 요약은 뒤 장들과 겹치므로 뺀다."""
    out = {str(i): n for i, n in enumerate(root.children, start=1)}
    if len(out) > FOCUS_MOST and _SUMMARY.search(root.children[0].title):
        del out["1"]
    return out


def _joined(names: list[str]) -> str:
    """AI 없이 짓는 묶음 이름. 이름들이 문장처럼 길면 이어 붙이지 않고 가장 짧은 것 하나로 부른다."""
    joined = " · ".join(names)
    return joined if len(joined) <= 60 else min(names, key=len)


def focuses(root: Node, data: dict | None, near: list[list[int]]) -> list[dict]:
    """글을 이루는 큰 중점들: 이름과 거기에 드는 큰 가지 번호. 모든 큰 가지가 한 곳에 든다.

    near는 AI가 못 했을 때 쓸, 이웃끼리 묶은 큰 가지 순서들.
    """
    names = {i: n.title for i, n in _chapters(root).items()}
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
    if 2 <= len(out) <= FOCUS_MOST:
        for i in sorted(left, key=int):  # 빠뜨린 장은 바로 앞 장이 있는 곳으로
            _, ids = min(out, key=lambda o: min((int(i) - int(x)) % 1000 for x in o[1]))
            ids.append(i)
    else:
        parts = [[str(i) for i in part if str(i) in names] for part in near]
        out = [(_joined([names[i] for i in part]), part) for part in parts if part]
    if len(out) < 2:
        return []  # 고를 것이 없다
    out = [(label, sorted(ids, key=int)) for label, ids in out]
    return [
        {"label": label, "about": about if (about := condense(" · ".join(names[i] for i in ids), ABOUT_MAX)) != label else None, "ids": ids}
        for label, ids in sorted(out, key=lambda o: int(o[1][0]))
    ]


def _fold(main: Node, gone: list[Node]) -> None:
    """작은 가지를 지우지 않고 큰 가지의 근거로 옮긴다."""
    if gone:
        main.units = ["\n".join([*main.units, *(line for c in gone for line in [c.title, *c.units])])]
        main.children = [c for c in main.children if not any(c is g for g in gone)]


def gather(root: Node, themes: list[tuple[str, list[str]]]) -> bool:
    """중점들을 큰 가지로 세우고, 거기에 드는 장을 그 아래에 넣는다. 장의 작은 가지는 장의 세부 내용이 된다.
    그래서 맵은 늘 중심 주제 / 큰 중점 / 장의 세 층이다.

    요약처럼 어느 중점에도 안 든 것은 중심 주제의 근거로 옮긴다. 묶을 것이 없으면 그대로 두고 False.
    """
    left = {str(i): n for i, n in enumerate(root.children, start=1)}
    mains = []
    for label, ids in themes:
        part = [left.pop(i) for i in dict.fromkeys(ids) if i in left]
        if len(part) == 1:  # 장 하나뿐이면 층을 더하지 않는다
            only = part[0]
            if only.title != label and not any(only.title in line for line in _lines(only)):
                only.units = ["\n".join([only.title, *only.units])]
            only.title = label
            mains.append(only)
        elif part:
            for n in part:
                pack(n)
                n.units = ["\n".join(n.units)] if n.units else []
            mains.append(Node(label, children=part, who=part[0].who))
    if len(mains) < 2:
        return False
    root.units = ["\n".join([*root.units, *(line for n in left.values() for line in _everything(n))])] if left else root.units
    root.children = mains
    return True


def apply(root: Node, data: dict, themed: bool = False, spoken: bool = False) -> int:
    """AI가 붙인 키워드를 가지에 옮긴다. 원래 문장은 근거로 남긴다. 이름을 바꾼 가지 수를 돌려준다.

    themed면 큰 가지는 사용자가 이미 본 중점 이름이라 바꾸지 않는다.
    """
    heard = "\n".join(_everything(root)) if spoken else ""
    if root.guessed and (topic := _usable(data.get("topic"), root, TOPIC_MAX, heard)):  # 글이나 파일에 적힌 제목은 바꾸지 않는다
        root.title = topic
    by_key = branches(root)
    used = {n.title for n in by_key.values()}
    minor: set[int] = set()
    renamed = 0
    for item in data["branches"]:
        n = by_key.get(str(item.get("id", ""))) if isinstance(item, dict) else None
        if n is None or themed and "-" not in str(item["id"]):
            continue
        if item.get("important") is False:
            minor.add(id(n))
        keyword = _usable(item.get("keyword"), n, heard=heard)
        if keyword and keyword not in used:
            used.add(keyword)
            if not any(n.title in line for line in _lines(n)):
                n.units = ["\n".join([n.title, *n.units])]
            n.title = keyword
            renamed += 1
    for n in by_key.values():
        gone = [c for c in n.children if id(c) in minor and not c.children and not c.packed]  # 장 하나를 통째로 접지는 않는다
        if len(n.children) - len(gone) >= KEEP_MIN:
            _fold(n, gone)
    return renamed


def wordy(root: Node, themed: bool = False) -> set[str]:
    """이름이 아직 문장이거나 너무 긴 가지의 번호. 중점 이름은 사용자가 이미 보고 고른 것이라 뺀다."""
    return {
        key for key, n in branches(root).items()
        if not (themed and "-" not in key) and (len(n.title) > KEYWORD_MAX or n.title.endswith("…") or ends_like_sentence(n.title))
    }


def shorten(root: Node, data: dict, only: set[str], spoken: bool = False) -> int:
    """문장으로 남은 가지만 키워드로 바꾼다. 원래 문장은 세부 내용의 첫 줄로 남긴다. 바꾼 수를 돌려준다."""
    heard = "\n".join(_everything(root)) if spoken else ""
    by_key = branches(root)
    used = {n.title for n in by_key.values()}
    done = 0
    for item in data["branches"]:
        key = str(item.get("id", "")) if isinstance(item, dict) else ""
        n = by_key.get(key) if key in only else None
        if n is None or not (keyword := _usable(item.get("keyword"), n, heard=heard, by_word=True)) or keyword in used:
            continue
        used.add(keyword)
        if not any(n.title in line for line in _lines(n)):
            n.units = ["\n".join([n.title, *n.units])]
        n.title = keyword
        done += 1
    return done
