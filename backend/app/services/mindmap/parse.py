"""글 → 나무. 제목(#), 굵은 줄, 번호·글머리표와 들여쓰기, 대화의 말한 사람 표시를 읽는다. AI 없음."""
import re
from collections import Counter
from dataclasses import dataclass, field

from app.services.mindmap.words import (
    NAME_MAX, announced, breaks_off, ends_with_noun, inside_quotes, is_chatter, join_lines, shorten, split_spoken,
)


class Opening(str):
    """새로 시작하는 문단(빈 줄 다음, 또는 긴 줄 하나)의 첫 문장. 글쓴이가 직접 나눈 자리라 묶을 때 가장 믿는다."""


@dataclass
class Node:
    """가지 하나. who: me(대화에서 내가 한 말) | ai(대화에서 AI가 한 말) | file(그 밖의 글)."""

    title: str
    units: list[str] = field(default_factory=list)  # 이 가지에 바로 딸린 문장들 (원문)
    children: list["Node"] = field(default_factory=list)
    who: str = "file"
    packed: bool = False  # 아래 가지들을 세부 내용으로 접어 넣은 가지인가
    guessed: bool = False  # 글에 제목이 없어 짐작한 중심 주제인가


@dataclass
class Turn:
    who: str  # me | ai
    text: str


# ---------------- 대화 읽기 ----------------
_ME = r"나의 말|내가 한 말|나|사용자|유저|질문|말씀하신 내용|You said|You|User|Human|Me|Prompt|Q"
_AI = (
    r"ChatGPT의 말|챗GPT의 말|Gemini의 응답|ChatGPT said|Claude said|Gemini said|Claude responded|"
    r"ChatGPT|챗GPT|챗지피티|GPT[-\w.]*|Claude|클로드|Gemini|제미나이|Copilot|코파일럿|Perplexity|퍼플렉시티|"
    r"Grok|뤼튼|클로바X|AI|Assistant|Response|답변|Bot|A"
)
_DECOR = r"[\s#>*_\[\]🧑👤🤖💬🙋]*"
# "나: 안녕" · "**ChatGPT:** …" · "## User" · "나의 말:" (표시만 있는 줄)
_ROLE = re.compile(
    rf"^{_DECOR}(?:(?P<me>{_ME})|(?P<ai>{_AI}))[\s*_\]]*(?:[:：][\s*_]*(?P<rest>.*)|(?P<alone>))$", re.IGNORECASE
)
# 한 글자 표시는 콜론이 있을 때만 믿는다 ("나"로만 된 줄은 흔한 글일 수 있다)
_NEEDS_COLON = {"나", "me", "q", "a", "ai", "질문", "답변", "you", "bot", "prompt", "response"}
_FENCE = re.compile(r"^\s*(```|~~~)")


def split_turns(text: str) -> tuple[str, list[Turn]]:
    """(첫 발화 앞의 글, 발화 목록). 대화가 아니면 발화 목록이 비어 있다."""
    lines = text.split("\n")
    found: list[tuple[int, str, str, str]] = []  # 줄 번호, me|ai, 표시, 나머지
    fenced = False
    for i, line in enumerate(lines):
        if _FENCE.match(line):
            fenced = not fenced
        if fenced:
            continue
        m = _ROLE.match(line)
        if not m:
            continue
        who = "me" if m.group("me") else "ai"
        label = (m.group("me") or m.group("ai")).lower()
        heading = line.lstrip().startswith("#")
        if m.group("rest") is None and label in _NEEDS_COLON and not heading:
            continue
        found.append((i, who, label, m.group("rest") or ""))

    # AI 답 속의 "질문: …"에 속지 않게, 역할마다 가장 자주 나온 표시 하나만 쓴다
    labels = {}
    for who in ("me", "ai"):
        counts = Counter(f[2] for f in found if f[1] == who)
        if not counts:
            return text, []
        labels[who] = counts.most_common(1)[0][0]
    marks = [f for f in found if f[2] == labels[f[1]]]

    turns: list[Turn] = []
    for n, (i, who, _, rest) in enumerate(marks):
        end = marks[n + 1][0] if n + 1 < len(marks) else len(lines)
        body = "\n".join([rest, *lines[i + 1 : end]]).strip()
        if not body:
            continue
        if turns and turns[-1].who == who:
            turns[-1].text += "\n\n" + body
        else:
            turns.append(Turn(who, body))
    return "\n".join(lines[: marks[0][0]]).strip(), turns


# ---------------- 문장 다듬기 ----------------
_AI_FILLER = re.compile(
    r"^(좋은 (질문|생각|아이디어|방향)|훌륭한 질문|맞습니다|맞아요|충분히 가능|가능성이 (있|높)은? ?는? ?아이디어|물론(이|입|이에)|네[,!. ]|알겠습니다|좋습니다|좋아요|도움이 되(셨|었)|"
    r"(더 )?궁금한 (점|것)|원하(시면|신다면)|필요하(시면|신다면)|추가로 (궁금|필요)|언제든|"
    r"Sure|Certainly|Of course|Great question|Let me know)",
    re.IGNORECASE,
)


def clean_inline(s: str) -> str:
    s = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", s)  # 링크는 글자만
    s = re.sub(r"【[^】]*】|\[\^?\d+\]", "", s)  # 출처 표시
    s = re.sub(r"(\*\*|__|`|~~)", "", s)
    s = re.sub(r"(?<=다)\.(?=[가-힣(])", ". ", s)  # "…가게다.(수정) 손님은"
    s = re.sub(r"(?<!\w)\*(\S.*?\S|\S)\*(?!\w)", r"\1", s)
    return re.sub(r"\s+", " ", s).strip()


_STOP = re.compile(r"[.!?。…]+[\"'”’」』)]?\s+")
_FINISHED = re.compile(r"[다요죠까음함임네오][.…]*[\"'”’」』)]?\s+$")
_REPORTED = re.compile(r"(?:이?라[고는며]|고|하[고며는]|는|란)(?:\s|$)")  # 따옴표 뒤에서 말을 받는 "…"라고


_SAID_ON = re.compile(r"이?라[고는며]\s")
_GASP = re.compile(r"(?:때|면|서|다가|니까?)\s(?:아|어|오|와|음|흠|앗|헉)$")


def sentences(paragraph: str) -> list[str]:
    """문장으로 끊는다. 따옴표 안의 "아!"나 말을 흐리는 "음... "은 문장의 끝이 아니다."""
    quoted = inside_quotes(paragraph)
    parts, start = [], 0
    for m in _STOP.finditer(paragraph):
        after = paragraph[m.end() :]
        if any(s <= m.start() < e - 1 for s, e in quoted) and not any(e == len(m.group().rstrip()) + m.start() for _, e in quoted):
            continue
        if any(e == len(m.group().rstrip()) + m.start() for _, e in quoted) and _REPORTED.match(after):
            continue
        # 따옴표 없이 옮긴 혼잣말: "비가 올 때 아! 우산이 있으면", "어떻게 하지? 라는 말"
        if _SAID_ON.match(after) or _GASP.search(paragraph[start : m.start()]):
            continue
        if m.group().startswith(("..", "…")) and not _FINISHED.search(paragraph[start : m.end()]):
            continue
        parts.append(paragraph[start : m.end()].strip())
        start = m.end()
    parts.append(paragraph[start:].strip())
    out: list[str] = []
    for p in filter(None, parts):
        if out and len(p) < 8:  # "네." 같은 토막은 앞 문장에 붙인다
            out[-1] += " " + p
        else:
            out.append(p)
    return out


_REQUEST_TAIL = re.compile(
    r"\s*(?:에 대해서?|에 관해서?|(?:에 |와 |과 )?관련해서?|좀|한번|자세히|간단히)*\s*"
    r"(?:(?P<noun>추천|정리|설명|비교|요약|분석|조사|제안|작성|번역|검토|계획)(?:을|를)?\s*(?:좀\s*)?해|알려|말해|가르쳐|찾아|보여|도와)\s*"
    r"(?:줘|줘요|주세요|주라|줄래|줄래요|줄 수 있어|줄 수 있나요|주실 수 있나요|봐|봐줘)[\s?!.~]*$"
)
TITLE_MAX = 40


def condense(text: str, limit: int = TITLE_MAX) -> str:
    """원문을 짧은 제목으로. 말을 지어내지 않고 첫 문장에서 부탁하는 말끝만 뗀다."""
    parts = sentences(clean_inline(text)) or [clean_inline(text)]
    s = parts[0]
    m = _REQUEST_TAIL.search(s)
    if m and m.start() >= 2:
        s = f"{s[: m.start()].strip()} {m.group('noun') or ''}".strip()
        s = s if m.group("noun") else re.sub(r"(?<=[가-힣]{2})[을를]$", "", s)
    s = s.strip(" .。,:：-–—·")
    if len(s) <= limit:
        return s
    cut = s[:limit].rsplit(" ", 1)[0] if " " in s[: limit] else s[:limit]
    return cut.rstrip(" ,.·") + "…"


_SENTENCE_END = re.compile(r"(다|요|죠|까|어|아|고|지만|는데|은데|음|함|네|야|거든|지|더라|데|듯|해|돼)[.!?…]*$")


def name_of(text: str) -> str:
    """가지 제목. 이름처럼 짧은 말은 그대로, 문장이면 줄인다."""
    title = condense(text)
    if not title.endswith("…") and len(title) <= NAME_MAX and not _SENTENCE_END.search(title):
        return title
    first = (sentences(clean_inline(text)) or [text])[0]
    if (what := announced(first)) and len(what) <= NAME_MAX:
        return what
    return shorten(re.sub(r"^말씀하신 (것|대로|바와)\S* ", "", first)) or title


# ---------------- 글의 뼈대 읽기 ----------------
_HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*$")
_CHAPTER = re.compile(r"^\s*(제\s*\d+\s*[장절]|[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+[.)])\s*(.*)$")
_BOLD_LINE = re.compile(r"^\s*(?:\*\*|__)([^*_]{2,60})(?:\*\*|__)\s*[:：]?\s*$")
_ITEM = re.compile(
    r"^(?P<indent>\s*)(?:(?P<bullet>[-*+•·▪◦○●■□▶])|(?P<num>\d{1,2}[.)]|\(\d{1,2}\)|[①-⑳])|(?P<ko>[가나다라마바사아자차카타파하][.)]))"
    r"(?:(?<=[①-⑳])\s*|\s+)(?P<text>\S.*)$"
)
_RULE = re.compile(r"^\s*([-*_=]\s*){3,}$")
_TABLE_RULE = re.compile(r"^\s*\|?[\s:|-]+\|?\s*$")
_LEAD = re.compile(r"^(?:\*\*|__)(?P<bold>[^*]{2,40}?)[:：]?(?:\*\*|__)\s*[:：–—-]?\s*(?P<rest>.*)$")
_COLON = re.compile(r"^(?P<head>[^:：.!?]{2,30})[:：]\s+(?P<rest>\S.*)$")


def _starts_block(line: str) -> bool:
    return bool(_HEADING.match(line) or _CHAPTER.match(line) or _BOLD_LINE.match(line) or _ITEM.match(line)
                or _RULE.match(line) or _FENCE.match(line) or line.lstrip().startswith("|"))


_TAG_LINE = re.compile(r"^\s*[<\[【]\s*([^<>\[\]【】]{1,20}?)\s*[>\]】]\s*$")
_NUMBER = re.compile(r"^\s*(?:[-*+•·▪◦○●■□▶]|\d{1,2}[.)]|\(\d{1,2}\)|[①-⑳])\s*")
PROSE = 80  # 이만큼 길면 메모 한 줄이 아니라 줄글 한 문단이다


def mark_headings(text: str) -> str:
    """'#' 없이 적은 절 제목("2. 시장 조사 결과", "<초안>")을 찾아 제목 표시를 붙인다.

    홀로 선 짧은 줄이 이름말로 끝나고 바로 뒤에 줄글이 오면 제목이다. 한 줄에 한 생각씩 적은 메모는 걸리지 않는다.
    """
    lines = text.split("\n")
    out = list(lines)
    filled = [i for i, line in enumerate(lines) if line.strip()]
    tags: list[int] = []
    maybe: list[tuple[int, int, str]] = []  # 제목 같지만 뒤가 짧은 줄: (filled 순서, 줄, 글)
    titled = any(_HEADING.match(line) or _BOLD_LINE.match(line) for line in lines)
    fenced = False
    for k, i in enumerate(filled[:-1]):
        line = lines[i]
        if _FENCE.match(line):
            fenced = not fenced
        if fenced or line.startswith(("  ", "\t")) or _HEADING.match(line) or _BOLD_LINE.match(line):
            continue
        if _TAG_LINE.match(line):
            tags.append(i)
            continue
        numbered = _NUMBER.match(line)
        body = line[numbered.end() :].strip() if numbered else line.strip()
        alone = k == 0 or filled[k - 1] < i - 1 or numbered and len(lines[i - 1].strip()) >= PROSE
        if not alone or not 2 <= len(body) <= NAME_MAX or re.search(r"[.,:;!?…\"'”’]$", body) or not ends_with_noun(body):
            continue
        following = [lines[n].strip() for n in filled[k + 1 : k + 7]]
        if not numbered and filled[k + 1] > i + 1:
            maybe.append((k, i, body))
        if _TAG_LINE.match(following[0]):
            following = following[1:]
        prose: list[str] = []
        for n, f in enumerate(following):
            if _starts_block(f) or n and len(f) < 18:
                break
            prose.append(f)
            if len(f) >= PROSE:
                break
        # 바로 뒤가 문장이 아니면 목록이나 메모의 한 줄이고, 말이 이어지면 종이 끝에서 끊긴 문장의 앞부분이다
        if len(" ".join(prose)) < PROSE or len(prose[0]) < 18 or not re.search(r"[다요죠까음함임네][.!?…\s]", " ".join(prose) + " "):
            continue
        if not breaks_off(line, prose[0], strict=True):
            out[i] = f"## {body}"
            titled = True
    # 다른 제목이 있는 문서라면 뒤에 한 문장만 오는 짧은 줄도 제목이다. 표 바로 위의 줄은 늘 제목이다
    for k, i, body in reversed(maybe):
        after = out[filled[k + 1]]
        if out[i] != lines[i]:
            continue
        if after.lstrip().startswith("|") or titled and len(after) >= 18 and re.search(r"[다요죠음함임]\.$", after):
            out[i] = f"## {body}"
            titled = True
        elif k == 0 and after.startswith("## "):  # 맨 위의 문서 이름
            out[i] = f"# {body}"
    # "<초안>" 같은 딱지: 제목이 따로 있으면 그 아래 칸, 딱지로만 나눈 글이면 딱지가 제목, 아니면 문단을 나누는 자리로만 쓴다
    mark = "###" if titled else "##" if len(tags) >= 3 or len(tags) == 2 and tags[0] == filled[0] else ""
    for i in tags:
        out[i] = f"{mark} {_TAG_LINE.match(lines[i]).group(1)}" if mark else ""
    return "\n".join(out)


def mend_lines(text: str) -> str:
    """문장 중간에서 바뀐 줄을 잇는다. 문서에서 옮긴 글은 종이 끝마다, 때로는 쪽마다 줄이 끊겨 있다.

    따옴표가 열린 채 끝났거나 "응답자의", "앱을 쓰는"처럼 뒤에 말이 더 와야 하는 줄, 그리고 줄 길이가
    고르게 꽉 찬 글만 잇는다. 한 줄에 한 생각씩 적은 메모는 그대로 둔다.
    """
    lines = text.split("\n")
    wrapped = _wrapped_lines(lines)
    out: list[str] = []
    prev = -1  # 바로 앞의 글 줄 (lines 기준)
    fenced = False
    for i, line in enumerate(lines):
        if _FENCE.match(line):
            fenced = not fenced
        if not line.strip():
            out.append(line)
            continue
        if prev >= 0 and not fenced and not _starts_block(line):
            far = i - prev > 1  # 사이에 빈 줄이 있다
            last = next(n for n in range(len(out) - 1, -1, -1) if out[n].strip())
            head = out[last]
            block = _HEADING.match(head) or _CHAPTER.match(head) or _BOLD_LINE.match(head) or _FENCE.match(head) or head.lstrip().startswith("|")
            if not block and (
                _quote_goes_on(head, lines[i : i + 6]) or prev in wrapped and not far or breaks_off(head, line, strict=far)
            ):
                out[last] = join_lines(head, line)
                del out[last + 1 :]
                prev = i
                continue
        out.append(line)
        prev = i
    return "\n".join(out)


def _quote_goes_on(head: str, following: list[str]) -> bool:
    """따옴표가 열린 채 끝났고, 몇 줄 안에 닫히나."""
    for a, b in ('""', "“”", "‘’", "「」", "『』"):
        still_open = head.count(a) % 2 == 1 if a == b else head.count(a) > head.count(b)
        if still_open and any(b in f for f in following):
            return True
    return False


def _wrapped_lines(lines: list[str]) -> set[int]:
    """폭이 정해진 글(PDF·메일 등)에서 다음 줄로 이어지는 줄 번호. 문장 끝과 상관없이 비슷한 길이로 꽉 찬 줄들이다."""
    out: set[int] = set()
    i = 0
    while i < len(lines):
        j = i
        while j < len(lines) and lines[j].strip() and (j == i or not _starts_block(lines[j])):
            j += 1
        full = [len(x.strip()) for x in lines[i : j - 1]]  # 마지막 줄은 짧을 수 있다
        if len(full) >= 2 and min(full) >= 18 and min(full) >= 0.8 * max(full) and len(lines[j - 1].strip()) <= 1.1 * max(full):
            unfinished = [n for n in range(i, j - 1) if not re.search(r"[.!?…。][\"'”’)]?$", lines[n].strip())]
            # 꽉 찬 줄이라도 줄마다 말이 맺혔으면 한 줄에 한 생각씩 적은 글이다
            if len(unfinished) * 2 >= len(full) and any(breaks_off(lines[n], lines[n + 1]) for n in unfinished):
                out.update(unfinished)
        i = max(j, i + 1)
    return out


def _item_node(raw: str, who: str) -> Node:
    """목록 한 줄 → 가지. '제목: 설명' 꼴이면 앞만 제목으로."""
    m = _LEAD.match(raw.strip()) or None
    if m:
        head, rest = clean_inline(m.group("bold")), clean_inline(m.group("rest"))
        return Node(name_of(head), sentences(rest), who=who)
    text = clean_inline(raw)
    m = _COLON.match(text)
    if m:
        return Node(name_of(m.group("head")), sentences(m.group("rest")), who=who)
    title = name_of(text)
    return Node(title, [] if title == text.strip(" .") else [text], who=who)


_ORDER = re.compile(r"^(?:제?\s*\d+\s*(?:단계|번|차|주차?|월|일|년차?|분기|순위|위)?|[①-⑳]|[가나다라마바사아자차카타파하A-Za-z]|Phase\s*\d+|Step\s*\d+)[.)]?$", re.IGNORECASE)


def _table_nodes(lines: list[str], who: str) -> list[Node]:
    """표 → 줄마다 가지 하나. 첫 칸이 이름, 나머지 칸이 근거다. 머리글 줄("항목 | 내용")은 가지가 되지 않는다."""
    ruled = any(_TABLE_RULE.match(line) for line in lines[1:2])
    rows = [[clean_inline(c) for c in line.strip().strip("|").split("|")] for line in lines if not _TABLE_RULE.match(line)]
    head: list[str] = []
    if len(rows) >= 2:
        rest = [c for row in rows[1:] for c in row if c]
        short = all(len(c) <= 20 and not _SENTENCE_END.search(c) and not re.search(r"\d{2}", c) for c in rows[0])
        if ruled or short and max(map(len, rest), default=0) > 1.5 * max(map(len, rows[0])):
            head, rows = rows[0], rows[1:]
    out = []
    for row in rows:
        cells = [(head[i] if i < len(head) else "", c) for i, c in enumerate(row) if c]
        if not cells:
            continue
        name = cells.pop(0)[1]
        if _ORDER.match(name) and cells:  # "1단계"만으로는 무슨 말인지 모른다
            name += " " + cells.pop(0)[1]
        # 칸이 여럿 남으면 무슨 칸인지 머리글을 붙인다. "내용" 같은 말은 붙여도 뜻이 없다
        told = [f"{h}: {c}" if len(cells) > 1 and h and not is_empty_name(h) else c for h, c in cells]
        title = name_of(name)
        out.append(Node(title, ([] if title == name.strip(" .") else [name]) + told, who=who))
    return out


_EMPTY_WORDS = set("항목 내용 구분 비고 분류 번호 순번 단계 상태 제목 설명 세부 상세 주요 기타 개요 목차 차례 표 그림 참고 및 no".split())


def is_empty_name(text: str) -> bool:
    """무엇에나 붙는 말뿐이라 무슨 이야기인지 알 수 없는 이름인가 ("항목 내용")."""
    words = re.findall(r"[^\W\d_]+", text.lower())
    return all(w in _EMPTY_WORDS for w in words)


def parse_outline(text: str, who: str = "file") -> Node:
    """제목·목록 구조를 나무로. 구조가 없으면 units만 채워진 뿌리 하나."""
    root = Node("", who=who)
    heads: list[tuple[int, Node]] = [(0, root)]  # 열려 있는 제목들 (깊이, 가지)
    items: list[tuple[int, str, Node]] = []  # 열려 있는 목록들 (들여쓰기, 표시 종류, 가지)
    para: list[str] = []
    table: list[str] = []
    fenced = False
    blank = True
    opening = False  # 지금 문단이 빈 줄 다음에 시작했나

    def flush():
        nonlocal para
        if para:
            target = items[-1][2] if items else heads[-1][1]
            first = opening
            for s in (p for s in sentences(clean_inline(" ".join(para))) for p in split_spoken(s)):
                if not (who == "ai" and _AI_FILLER.match(s) or is_chatter(s)):
                    target.units.append(Opening(s) if first else s)
                    first = False
        para = []

    def open_heading(level: int, title: str):
        nonlocal items
        flush()
        items = []
        while heads[-1][0] >= level:
            heads.pop()
        node = Node(condense(title), who=who)
        heads[-1][1].children.append(node)
        heads.append((level, node))

    def close_table():
        nonlocal table, items
        if table:
            items = []
            heads[-1][1].children += _table_nodes(table, who)
        table = []

    for line in [*mend_lines(mark_headings(text)).split("\n"), ""]:
        if table and not line.lstrip().startswith("|"):
            close_table()
        if _FENCE.match(line):
            flush()
            fenced = not fenced
            continue
        if fenced:  # 코드는 마인드맵에 넣지 않는다
            continue
        if not line.strip():
            flush()
            blank = True
            continue
        if _RULE.match(line):
            flush()
            items = []
            blank = True
            continue
        if m := _HEADING.match(line):
            # "## 1. 준비물"처럼 제목에 붙은 번호는 뗀다
            open_heading(len(m.group(1)), re.sub(r"^\d{1,2}[.)]\s+", "", clean_inline(m.group(2))))
        elif m := _CHAPTER.match(line):
            open_heading(1, clean_inline(m.group(2)) or m.group(1))
        elif m := _BOLD_LINE.match(line):
            open_heading(7, re.sub(r"^\d{1,2}[.)]\s+", "", clean_inline(m.group(1))))
        elif m := _ITEM.match(line):
            flush()
            indent = len(m.group("indent").expandtabs(4))
            kind = "bullet" if m.group("bullet") else "num" if m.group("num") else "ko"
            while items and items[-1][0] > indent:
                items.pop()
            # 같은 들여쓰기에 같은 표시가 열려 있으면 형제, 표시가 다르면 그 아래 ("1. …" 밑의 "- …")
            for n, (ind, k, _) in enumerate(items):
                if ind == indent and k == kind:
                    items = items[:n]
                    break
            node = _item_node(m.group("text"), who)
            (items[-1][2] if items else heads[-1][1]).children.append(node)
            items.append((indent, kind, node))
        else:
            s = line.strip()
            if s.startswith("|"):
                if not table:
                    flush()
                table.append(s)
                blank = False
                continue
            # 글머리표 목록이 끝나고 새 문단이 시작되면 목록 밖의 글이다
            if blank and items and items[-1][1] == "bullet" and not line.startswith((" ", "\t")):
                items = []
            # 줄마다 한 생각씩 적은 메모는 줄을 잇지 않는다 (긴 줄이 문장 중간에서 끊겼을 때만 잇는다)
            if para and (len(para[-1]) < 35 or re.search(r"[.!?…다요음함죠]$", para[-1])):
                flush()
            if not para:
                opening = blank or len(s) >= PROSE
            para.append(s)
        blank = False
    flush()
    return root
