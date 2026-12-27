"""나무 → 3단계 마인드맵 (중심 주제 / 큰 가지 / 작은 가지 + 근거 원문).

원칙: 글에 이미 있는 구조와 순서를 먼저 쓴다. 층이 부족하거나 가지가 너무 많을 때만 임베딩으로 '이웃한 것끼리' 묶는다.
(2026-12-23 실측: 뜻만으로 묶으면 거의 맞지 않고, 이웃 순서를 쓰면 크게 좋아진다.)
소제목이 없는 글을 기본으로 본다. 나누는 근거는 문단(빈 줄) → 이야기가 바뀌는 말("또 하나는", "무엇보다") → 문장의 뜻 순서로 믿는다.
제목은 지어내지 않고 원문의 낱말로 줄여 쓴다 (words.py).
"""
import re
from pathlib import PurePath
from typing import Callable

import numpy as np

from app.services.mindmap.parse import (
    TITLE_MAX, Node, Opening, clean_inline, condense, is_empty_name, mend_lines, name_of, parse_outline, sentences, split_turns,
)
from app.services.mindmap.words import announced, group_name, link_after, opens_topic, split_spoken

Embed = Callable[[list[str]], np.ndarray]

DEPTH = 3  # 중심 주제를 포함한 층 수
MAIN = (3, 7)  # 큰 가지 수
SUB = (3, 4)  # 큰 가지 하나의 작은 가지 수. 한눈에 들어오도록 적게 두고, 나머지는 뜻이 가까운 것끼리 묶어 근거로 남긴다
ONE_EACH = 4  # 큰 가지 안의 문장이 이만큼까지면 문장 하나가 작은 가지 하나
CHAPTERS = 12  # 글쓴이가 나눈 장은 이만큼까지 묶지 않고 큰 가지로 둔다
FOCUS = (3, 4)  # 고를 중점 수
MIN_UNITS = 8  # 문장이 이보다 적으면 묶지 않고 그대로 가지로
MAX_UNITS = 160  # 임베딩할 조각 상한. 넘으면 이웃 문장을 합친다
MAX_SUB_UNITS = 40  # 큰 가지 하나 안에서
NOTE_MAX = 6000


# ---------------- 이웃끼리 묶기 ----------------
def segment(vectors: np.ndarray, lo: int, hi: int, links: list[float] | None = None) -> list[tuple[int, int]]:
    """순서를 지키는 Ward 군집. [시작, 끝) 구간 목록. 개수는 lo~hi 중 합치는 비용이 가장 크게 뛰는 곳.

    links[i]: i번째 조각 바로 앞에서 이야기가 바뀌는 정도 (1보다 크면 잘 안 합치고, 작으면 먼저 합친다)
    """
    n = len(vectors)
    if n <= lo:
        return [(i, i + 1) for i in range(n)]
    x = vectors - vectors.mean(0)  # e5 계열은 값이 한곳에 몰려 평균을 빼야 차이가 드러난다
    x = x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-9)
    parts = [(i, i + 1, x[i]) for i in range(n)]  # 시작, 끝, 중심
    snapshots: dict[int, list[tuple[int, int]]] = {}
    cost_to_leave: dict[int, float] = {}  # k개에서 k-1개로 합칠 때 드는 비용
    while len(parts) > 1:
        k = len(parts)
        costs = []
        for (s1, e1, c1), (s2, e2, c2) in zip(parts, parts[1:]):
            a, b = e1 - s1, e2 - s2
            costs.append(a * b / (a + b) * float(np.sum((c1 - c2) ** 2)) * (links[s2] if links else 1.0))
        j = int(np.argmin(costs))
        if k <= hi:
            snapshots[k] = [(s, e) for s, e, _ in parts]
            cost_to_leave[k] = costs[j]
        if k == lo:
            break
        (s1, e1, c1), (s2, e2, c2) = parts[j], parts[j + 1]
        a, b = e1 - s1, e2 - s2
        parts[j : j + 2] = [(s1, e2, (c1 * a + c2 * b) / (a + b))]
    # 여기서 더 합칠 때 비용이 가장 크게 뛰는 k. 한 문장짜리 외톨이 구간이 생기는 k는 되도록 피한다
    ks = sorted(snapshots)
    solid = [k for k in ks if min(e - s for s, e in snapshots[k]) >= 2] or ks
    # 한 가지에 너무 많이 몰리면 더 잘게 나눈 쪽을 고른다
    solid = [k for k in solid if max(e - s for s, e in snapshots[k]) <= max(7, -(-n // 3))] or solid
    best = max(solid, key=lambda k: cost_to_leave[k] - cost_to_leave.get(k + 1, 0.0))
    return snapshots[best]


def nearest_center(vectors: np.ndarray) -> int:
    return int(np.argmax(vectors @ vectors.mean(0)))


# ---------------- 층 맞추기 ----------------
def _all_text(n: Node) -> str:
    return " ".join([n.title, *n.units, *(_all_text(c) for c in n.children)])


def outline_text(n: Node, depth: int = 0) -> list[str]:
    pad = "  " * depth
    lines = [f"{pad}- {n.title}", *(f"{pad}  {line}" for u in n.units if u != n.title for line in u.split("\n"))]
    for c in n.children:
        lines += outline_text(c, depth + 1)
    return lines


def pack(n: Node) -> None:
    """아래 가지들을 이 가지의 세부 내용으로 접어 넣는다."""
    if n.children:
        n.units = [*n.units, *(line for c in n.children for line in outline_text(c))]
        n.children, n.packed = [], True


def _remember(embed: Embed) -> Embed:
    """같은 문장을 큰 가지에서도 작은 가지에서도 견주므로, 한 번 만든 벡터는 이 글을 읽는 동안 다시 쓴다."""
    known: dict[str, np.ndarray] = {}

    def once(texts: list[str]) -> np.ndarray:
        new = [t for t in dict.fromkeys(texts) if t not in known]
        if new:
            known.update(zip(new, embed(new)))
        return np.array([known[t] for t in texts])

    return once


def _leaf(unit: str, who: str) -> Node:
    title = name_of(unit)
    return Node(title, [] if title == unit.strip(" .") else [unit], who=who)


def _name_group(part: list[str], others: list[str], embed: Embed) -> str:
    """묶음을 대표하는 말. 되풀이되는 낱말이 뚜렷하면 그 말, 아니면 묶음의 한가운데 있는 문장."""
    openings = [u for u in part if isinstance(u, Opening)]
    if len(openings) < 2:
        if opens_topic(part[0]):
            return name_of(part[0])
        name = group_name(part, others, share=0.6)
        if " " in name:  # "재료" 한 낱말로는 무슨 이야기인지 모른다
            return name
    candidates = openings if len(openings) >= 2 else part  # 문단을 여는 문장은 대개 그 문단을 대표한다
    return name_of(candidates[nearest_center(embed(candidates))])


def _blocks(units: list[str]) -> list[tuple[int, int]]:
    """글쓴이가 빈 줄로 나눈 문단들. 한 줄마다 띄어 쓴 글처럼 문단이 뜻이 없으면 빈 목록."""
    starts = sorted({0, *(i for i, u in enumerate(units) if isinstance(u, Opening))})
    return list(zip(starts, [*starts[1:], len(units)])) if len(units) >= 1.5 * len(starts) else []


def _from_units(units: list[str], who: str, embed: Embed, lo: int, hi: int, one_each: int) -> list[Node]:
    """문장들만 있는 글 → 가지들. 적으면 문장 하나가 가지 하나."""
    blocks = _blocks(units)
    if len(blocks) < lo and len(units) <= one_each:
        return [_leaf(u, who) for u in units]
    if len(blocks) > MAX_UNITS or len(blocks) < lo:
        limit = MAX_UNITS if lo == MAIN[0] and hi == MAIN[1] else MAX_SUB_UNITS
        if len(units) > limit:
            step = -(-len(units) // limit)
            parts = [units[i : i + step] for i in range(0, len(units), step)]
            units = [Opening(" ".join(p)) if isinstance(p[0], Opening) else " ".join(p) for p in parts]
            blocks = _blocks(units)
    links = [link_after(u) * (3.0 if isinstance(u, Opening) else 1.0) for u in units]
    if lo <= len(blocks) <= hi:
        spans, by_writer = blocks, True
    elif len(blocks) > hi:  # 문단이 많으면 문단끼리 묶는다
        v = embed([" ".join(units[s:e])[:200] for s, e in blocks])
        merged = segment(v, lo, hi, [links[s] for s, _ in blocks])
        spans, by_writer = [(blocks[s][0], blocks[e - 1][1]) for s, e in merged], False
    else:
        spans, by_writer = segment(embed(units), lo, hi, links), False
    out = []
    for s, e in spans:
        part = units[s:e]
        if len(part) == 1:
            out.append(_leaf(part[0], who))
        else:
            name = name_of(part[0]) if by_writer or (s, e) in blocks else _name_group(part, units[:s] + units[e:], embed)
            out.append(Node(name, part, who=who))
    return out


def _group(nodes: list[Node], embed: Embed, lo: int, hi: int) -> list[Node]:
    """가지가 너무 많으면 이웃한 것끼리 묶어 한 층 위를 만든다."""
    v = embed([_all_text(n)[:200] for n in nodes])
    out = []
    for s, e in segment(v, lo, hi):
        part = nodes[s:e]
        if len(part) == 1:
            out.append(part[0])
            continue
        joined = " · ".join(p.title for p in part)
        if len(joined) > TITLE_MAX:
            joined = part[nearest_center(v[s:e])].title
        out.append(Node(joined, children=part, who=part[0].who))
    return out


def near_mains(root: Node, embed: Embed) -> list[list[int]]:
    """이웃한 큰 가지끼리 묶은 서너 덩어리 (1부터 센 순서). 사용자가 고를 중점이 된다."""
    n = len(root.children)
    if n <= FOCUS[1] + 1:  # 이만하면 그대로 고를 만하다
        return [[i] for i in range(1, n + 1)]
    v = embed([_all_text(m)[:200] for m in root.children])
    return [list(range(s + 1, e + 1)) for s, e in segment(v, *FOCUS)]


def _lift(n: Node) -> Node:
    """가지가 하나뿐인 층은 접는다 (글 전체를 감싼 큰 제목 등)."""
    while len(n.children) == 1 and n.children[0].children:
        only = n.children[0]
        n = Node(n.title or only.title, [*n.units, *only.units], only.children, n.who)
    return n


_BACK_MATTER = re.compile(r"^(?:부록\s*)?(?:출처|참고\s*(?:문헌|자료)|인용\s*(?:문헌|자료)|각주|목차|차례|references|bibliography|(?:table of )?contents)$", re.IGNORECASE)


def _prune(n: Node, above: tuple[str, ...] = ()) -> None:
    """내용 없이 이름만 있는 가지 가운데 뜻이 없거나("항목 내용") 위 가지 이름을 되풀이하는 것을 뺀다."""

    def key(t: str) -> str:
        return re.sub(r"\W", "", t).lower()

    above = (*above, key(n.title))
    for c in n.children:
        _prune(c, above)
    body = [c for c in n.children if not _BACK_MATTER.match(c.title)]
    n.children = body or n.children  # 목차와 출처는 생각이 아니다
    n.children = [c for c in n.children if c.children or c.units or not (is_empty_name(c.title) or key(c.title) in above)]
    n.units = [u for u in n.units if not is_empty_name(u) and key(u) not in above]


def fit_levels(root: Node, embed: Embed) -> Node:
    _prune(root)
    root = _lift(root)
    mains = root.children
    if len(mains) >= 2 and len(root.units) >= 3:  # 제목들 밖에 적은 글도 가지로 남긴다
        mains = [Node(name_of(root.units[0]), root.units, who=root.who), *mains]
        root.units = []
    if len(mains) < 2:
        if len(mains) == 1 and not root.units and mains[0].units:  # 제목 하나에 딸린 글이면 그 제목이 중심 주제
            root.title = root.title or mains[0].title
        units = root.units + [u for m in mains for u in ([m.title] if not m.units else m.units)]
        mains = _from_units(units, root.who, embed, *MAIN, one_each=MIN_UNITS - 1)
        root = Node(root.title, [], mains, root.who)
    if len(mains) > MAIN[1]:
        # 장마다 내용이 있으면 "시장 · 경쟁 분석"처럼 이어 붙이지 않고 글쓴이가 나눈 대로 둔다
        # (중점마다 한데 모으는 일은 keywords.gather가 한다)
        if not (root.who == "file" and len(mains) <= CHAPTERS and all(m.children or len(m.units) >= 2 for m in mains)):
            mains = _group(mains, embed, *MAIN)
    for m in mains:
        # "<초안>", "<고친 글>"처럼 한두 덩이로만 나뉘고 글이 많으면 문단을 바로 작은 가지로 펼친다
        if 1 <= len(m.children) <= 2 and not any(c.children for c in m.children) and sum(len(_blocks(c.units)) for c in m.children) > 3:
            m.units = [*m.units, *(u for c in m.children for u in c.units)]
            m.children = []
        if not m.children and len(m.units) >= 2:
            subs = _from_units(m.units, m.who, embed, *SUB, one_each=ONE_EACH)
            if len(subs) >= 2:
                # 큰 가지 이름이 된 문장은 작은 가지로 또 내지 않는다
                same = [c for c in subs if c.title == m.title and len(c.units) < 2]
                m.children = [c for c in subs if c not in same]
                m.units = [u for c in same for u in c.units or [c.title]]
                for c in m.children:
                    if c.title == m.title:
                        c.title = name_of(c.units[1])
        if len(m.children) > SUB[1]:
            m.children = _group(m.children, embed, *SUB)
        for sub in m.children:  # 3층 아래는 세부 내용으로 접는다
            pack(sub)
    root.children = mains
    return root


# ---------------- 대화 ----------------
_FOLLOW_UP = re.compile(
    r"^(응|어|네|넵|예|좋아|좋네|그래|오케이|ok|okay|yes|ㅇㅇ|ㅇㅋ|계속|이어서|다음|더|고마워|감사|맞아|오+|와+)", re.IGNORECASE
)


def _dialogue(turns, embed: Embed) -> Node:
    """질문 하나와 그 답을 큰 가지 하나로. '응 계속해줘' 같은 짧은 이어가기는 앞 가지에 붙인다."""
    root = Node("", who="me")
    # 질문이 많으면 질문끼리 묶이면서 답은 근거로 접힌다. 접힐 답을 애써 묶지 않는다
    many = sum(t.who == "me" for t in turns) > 2 * MAIN[1]
    for t in turns:
        if t.who == "me":
            said = [s for line in mend_lines(t.text).split("\n") if line.strip() for p in sentences(clean_inline(line)) for s in split_spoken(p)]
            if not said:
                continue
            short = len(re.sub(r"\W", "", t.text)) <= 14 and _FOLLOW_UP.match(t.text.strip())
            if short and root.children:
                continue
            # 부탁이 담긴 마지막 문장보다 첫 문장이 주제일 때가 많다
            asked = next((s for s in said if s.endswith("?")), said[0])
            node = Node(name_of(asked if len(said[0]) > TITLE_MAX else said[0]), who="me")
            if len(said) > 1 or node.title != said[0].strip(" ."):
                node.units = said
            # 길게 적은 내 생각은 AI 답과 나란히 작은 가지로 남긴다
            if len(said) >= 3:
                node.children = [_leaf(s, "me") for s in said if s != asked][:3]
            root.children.append(node)
        else:
            answer = _lift(parse_outline(t.text, who="ai"))
            if not root.children:
                root.children.append(Node(condense(t.text), who="ai"))
            q = root.children[-1]
            if answer.children:
                q.children += answer.children
                if answer.units:
                    q.units += [f"AI: {u}" for u in answer.units]
            else:
                units = answer.units
                q.children += [_leaf(u, "ai") for u in units] if many else _from_units(units, "ai", embed, *SUB, one_each=ONE_EACH)
    if len(root.children) == 1:  # 질문이 하나면 그 질문이 중심 주제
        root = root.children[0]
    return root


_GENERIC_NAME = re.compile(
    r"^[\s\d_.-]*(chat|chatgpt|claude|gemini|conversation|untitled|new|대화|대화내용|제목 ?없음|새 ?텍스트 ?문서|메모|노트|note|text|txt|download|export|kakaotalk)?[\s\d_().-]*$",
    re.IGNORECASE,
)


def _said(n: Node) -> list[str]:
    return [*(n.units or [n.title] * bool(n.title)), *(u for c in n.children for u in _said(c))]


def _topic(root: Node, file_name: str | None, preamble: str) -> str:
    """중심 주제: 글 맨 앞의 큰 제목 → 파일 이름 → "오늘은 …을 알아보겠습니다" → 글 전체에서 되풀이되는 낱말 → 첫 큰 가지."""
    if m := re.search(r"^\s*#{1,2}\s+(.+)$", preamble, re.MULTILINE):
        return condense(m.group(1))
    if root.title:
        return root.title
    stem = re.sub(r"[_]+", " ", PurePath(file_name).stem).strip() if file_name else ""
    if re.search(r"[가-힣]{2}|[A-Za-z]{3}", stem) and not _GENERIC_NAME.match(stem):
        return condense(stem)
    if not root.children:
        return "새 마인드맵"
    root.guessed = True
    said = _said(root)
    told = next((what for u in said[:12] if (what := announced(u))), "")
    return condense(told) if told else group_name(said, [], opening=2.0) or root.children[0].title


def _note(n: Node) -> str | None:
    text = "\n".join(u for u in n.units if u.strip(" .") != n.title).strip()
    return (text[:NOTE_MAX].rstrip() + "…" if len(text) > NOTE_MAX else text) or None


def _dedupe(nodes: list[Node]) -> list[Node]:
    seen: dict[str, Node] = {}
    for n in nodes:
        if not n.title:
            continue
        key = re.sub(r"\W", "", n.title)
        if key in seen:
            seen[key].units += n.units
            seen[key].children += n.children
        else:
            seen[key] = n
    return list(seen.values())


def build_map(text: str, file_name: str | None, embed: Embed) -> Node:
    """완성된 마인드맵의 뿌리. units는 화면에 '근거'로 보여 줄 원문 한 덩어리(0~1개)."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\ufeff", "").replace("\u00a0", " ").replace("\x00", "")
    embed = _remember(embed)
    preamble, turns = split_turns(text)
    root = _dialogue(turns, embed) if turns else parse_outline(text)
    root = fit_levels(root, embed)
    root.title = _topic(root, file_name, preamble if turns else "")
    if file_name and root.title == condense(PurePath(file_name).stem):
        _prune(root)  # 파일 이름을 되풀이하는 가지

    def finish(n: Node):
        n.children = _dedupe(n.children)
        note = _note(n)
        n.units = [note] if note else []
        for c in n.children:
            finish(c)

    finish(root)
    return root
