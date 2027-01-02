"""회의 글 → 번호 붙은 문장 → AI가 뽑은 항목 검사.

AI가 낸 항목은 근거 문장 번호가 실제 문장을 가리킬 때만 쓴다. 담당자와 날짜도 회의에서 말한 것만 남긴다.
"""
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta

from app.services.mindmap.parse import sentences
from app.services.mindmap.words import split_spoken

KINDS = ("decided", "open", "assumption", "todo", "idea")
MOST = {"assumption": 3}  # 한 번에 물어볼 가정은 적게
MOST_EACH = 15
# 못 정한 것의 상황: 무엇이 문제인지 모름 | 방법이 없음 | 나온 것 가운데 못 고름 | 알아봐야 정할 수 있음 | 사람끼리 더 맞춰야 함
WAYS = ("problem", "ideas", "choose", "info", "talk")
UNSURE = "ideas"  # 애매하면: 안건을 그대로 풀 문제로 두고 바로 적을 수 있고, 거기서 문제부터 다시 찾을 수도 있다
CHOICES_MAX = 5
QUOTE_LINES = 3
QUOTE_MAX = 400
TEXT_MAX = 200

_SPEAKER = re.compile(r"^\s*([^\s:：][^:：]{0,19}?)\s*[:：]\s+(?=\S)")
_WHEN = re.compile(r"\d|[월화수목금토일]요일|오늘|내일|모레|글피|주말|이번|다음|월말|연말")


@dataclass
class Found:
    kind: str
    text: str
    quote: str
    who: str | None = None
    due_on: date | None = None
    route: dict | None = None


def route(item: dict, lines: list[str]) -> dict:
    """AI가 판단한 상황. 회의 낱말이 하나도 없는 선택지는 버리고, 고를 것이 둘이 안 되면 고르기로 보내지 않는다."""
    def line(v, most: int) -> str:
        return " ".join(v.split())[:most] if isinstance(v, str) else ""

    whole = re.sub(r"\W", "", " ".join(lines))
    choices: list[str] = []
    for c in item.get("choices") if isinstance(item.get("choices"), list) else []:
        text = line(c, TEXT_MAX)
        words = [w[:2] for w in re.findall(r"\w{2,}", text)]
        if words and any(w in whole for w in words) and text not in choices:
            choices.append(text)
    way = item.get("way")
    if way not in WAYS or (way == "choose" and len(choices) < 2):
        return {"way": UNSURE, "why": "", "next": "", "choices": []}
    return {
        "way": way, "why": line(item.get("why"), 60), "next": line(item.get("next"), TEXT_MAX) if way in ("ideas", "info") else "",
        "choices": choices[:CHOICES_MAX] if way == "choose" else [],
    }


def to_lines(text: str) -> list[str]:
    """문장마다 하나씩. "이름: 말"로 적힌 녹취록이면 나눈 문장마다 이름을 다시 붙인다."""
    out = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = _SPEAKER.match(line)
        name = f"{m.group(1)}: " if m else ""
        for s in sentences(line[m.end():] if m else line):
            out += [name + part.strip() for part in split_spoken(s) if part.strip()]
    return out


def speakers(text: str) -> list[str]:
    """녹취록에 적힌 말한 사람. "장소: 학교" 같은 줄과 헷갈리지 않게 두 번 이상 나온 이름만 본다."""
    names = Counter(m.group(1) for m in map(_SPEAKER.match, text.splitlines()) if m)
    return [n for n, times in names.items() if times >= 2 and not re.search(r"\d{1,2}$|^\d", n) and len(n) <= 10][:30]


def numbered(lines: list[str]) -> str:
    return "\n".join(f"[{i}] {line}" for i, line in enumerate(lines, start=1))


def _who(name, quote: str, people: list[str]) -> str | None:
    name = name.strip() if isinstance(name, str) else ""
    return name[:40] if name and (name in people or name in quote) else None


def _due(value, quote: str, held_on: date) -> date | None:
    try:
        d = date.fromisoformat(value.strip())
    except (AttributeError, ValueError):
        return None
    return d if _WHEN.search(quote) and held_on <= d <= held_on + timedelta(days=400) else None


def pick(data: dict, lines: list[str], held_on: date, people: list[str]) -> list[Found]:
    """쓸 수 있는 항목만."""
    out: list[Found] = []
    seen: set[str] = set()
    for item in data.get("items") or []:
        if not isinstance(item, dict) or item.get("kind") not in KINDS or not isinstance(item.get("text"), str):
            continue
        kind, text = item["kind"], " ".join(item["text"].split())[:TEXT_MAX]
        at = item.get("lines")
        if not text or not isinstance(at, list) or not at or not all(type(n) is int and 1 <= n <= len(lines) for n in at):
            continue
        same = re.sub(r"[\s.,?!]", "", text)
        if same in seen or sum(f.kind == kind for f in out) >= MOST.get(kind, MOST_EACH):
            continue
        seen.add(same)
        quote = "\n".join(lines[n - 1] for n in sorted(set(at))[:QUOTE_LINES])[:QUOTE_MAX]
        found = Found(kind, text, quote)
        if kind == "todo":
            found.who, found.due_on = _who(item.get("who"), quote, people), _due(item.get("due_on"), quote, held_on)
        if kind == "open":
            found.route = route(item, lines)
        out.append(found)
    return out


def options(data: dict, shown: list[str]) -> list[dict]:
    """고를 수 있는 추천만. 이미 보여 준 것과 같은 말은 뺀다."""
    out, seen = [], {re.sub(r"\W", "", s) for s in shown}
    for o in data.get("options") or []:
        if not isinstance(o, dict) or o.get("kind") not in ("decide", "do") or not isinstance(o.get("text"), str):
            continue
        text = " ".join(o["text"].split())[:TEXT_MAX]
        same = re.sub(r"\W", "", text)
        if not same or same in seen:
            continue
        seen.add(same)
        out.append({"kind": o["kind"], "text": text, "why": " ".join(str(o.get("why") or "").split())[:100]})
    return out[:3]


def check(data: dict, lines: list[str], held_on: date, people: list[str]) -> str | None:
    if not isinstance(data.get("items"), list):
        return "items 없음"
    return "근거 있는 항목이 없음" if data["items"] and not pick(data, lines, held_on, people) else None


def said(quote: str | None, text: str) -> list[str]:
    """근거가 된 말에서 안건 글과 겹치지 않는 것만, 말한 사람 이름은 떼고. 맞장구 같은 짧은 말은 뺀다."""
    def bare(s: str) -> str:
        return re.sub(r"\W", "", _SPEAKER.sub("", s))

    out = []
    for line in (quote or "").split("\n"):
        words = _SPEAKER.sub("", line).strip()
        if len(bare(line)) >= 10 and bare(line) not in bare(text) and bare(text) not in bare(line):
            out.append(words)
    return out
