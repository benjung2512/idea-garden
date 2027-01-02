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


_TO_DO = re.compile(r"([가-힣]+)지$")
_WH = re.compile(r"무엇|뭐|뭘|언제|누가|누구|어디|어떻|어떤|어느|얼마|몇|왜|무슨")
_RIEUL = ("만들", "열", "팔", "늘", "풀", "돌", "밀", "놀", "알", "걸")  # 말의 줄기가 ㄹ로 끝나는 동사: 만들지 → 만들기


def _doing(clause: str) -> str | None:
    """"낮에 보낼지" → "낮에 보내기". ~ㄹ지로 끝나지 않으면 None."""
    m = _TO_DO.search(clause)
    if m is None or (ord(m.group(1)[-1]) - 0xAC00) % 28 != 8:  # 8 = 받침 ㄹ
        return None
    stem = m.group(1)
    if not stem.endswith(_RIEUL):
        stem = stem[:-1] if stem.endswith("을") and len(stem) > 1 else stem[:-1] + chr(ord(stem[-1]) - 8)
    return f"{clause[: m.start()]}{stem}기"


def either(text: str) -> list[str]:
    """"낮에 보낼지 저녁에 보낼지", "낮이냐 저녁이냐", "낮과 저녁 중 언제"처럼 답이 이미 둘 이상 적힌 안건이면 그 답들. 아니면 []."""
    text = " ".join(text.split())
    parts = [p.strip(" ,") for p in re.findall(r".*?[가-힣]지(?=[\s,]|$)", text)]
    parts = [re.sub(r"^(?:아니면|또는|혹은)\s+", "", p) for p in parts]
    parts = [p for p in parts if _doing(p)]  # "정하지 못함"의 "정하지" 같은 말은 뺀다
    doing = [_doing(p) for p in parts]
    if len(parts) >= 2:
        if any(_WH.search(p) for p in parts):  # "무엇을 할지 언제 할지"는 고를 답이 아니다
            return []
        if len(parts) == 2 and parts[1] == "말지":
            return [doing[0], "하지 않기"]
        first = parts[0].split()
        for i, p in enumerate(parts[1:], start=1):  # "알림을 낮에 보낼지 저녁에 보낼지"의 뒤쪽에도 "알림을"을 붙인다
            words = p.split()
            if len(first) == len(words) + 1 and first[-1] == words[-1]:
                doing[i] = f"{first[0]} {doing[i]}"
        return list(dict.fromkeys(doing))[:CHOICES_MAX]
    found = re.findall(r"(\S+?)(?:이냐|냐)(?=[\s,]|$)", text)
    if len(found) < 2:
        m = re.search(r"(\S+?)(?:와|과|이랑|랑|하고|,|\s또는|\s혹은|\s아니면)\s(\S+)\s중(?:에서?)?\s(?:무엇|뭐|뭘|언제|누구|어디|어떤|어느|하나)", text)
        found = list(m.groups()) if m else []
    found = [] if any(_WH.search(f) for f in found) else list(dict.fromkeys(found))
    return found[:CHOICES_MAX] if len(found) >= 2 else []


ACTIVE = ("problem", "ideas", "choose")  # 사용자가 여기서 생각을 이어 갈 수 있는 상황


def filled(r: dict | None) -> dict:
    return {"way": UNSURE, "second": "", "why": "", "next": "", "choices": [], **(r or {})}


def unjudged(r: dict | None) -> bool:
    """아직 판단하지 않았거나, 두 번째 상황까지 정하기 전에 정리한 안건."""
    return r is None or "second" not in r


def seen(text: str, was: dict | None) -> dict | None:
    """화면에 줄 상황. 답이 이미 적힌 안건은 판단하기 전이라도 생각을 적는 화면으로 보내지 않는다."""
    if was is None and not either(text):
        return None
    r = filled(was)
    found = either(text) if unjudged(was) and r["way"] in ("ideas", "problem") else []
    if found:
        r |= {"way": "choose", "second": r["way"], "next": "", "choices": found}
    return r


def turn(text: str, was: dict | None, way: str) -> dict:
    """"이게 아니에요": 다른 상황으로 바꾼다. 다시 누르면 돌아올 수 있게, 앞 상황에 맞춰 만든 글은 넣어 둔다."""
    r = filled(seen(text, was))
    if r["way"] == way:
        return r
    mine = ("why", "next")
    back = r.get("other") if r["second"] == way else None
    out = {**r, **{k: "" for k in mine}, **(back or {}), "way": way, "second": r["way"], "other": {k: r[k] for k in mine}}
    if way == "choose":
        out["choices"] = r["choices"] or either(text)
    return out


def judge(data: dict, items: list[tuple[int, str, str]]) -> dict[int, dict]:
    """뒤늦게 판단한 안건들. items는 (번호, 안건, 그때 나온 말)."""
    known = {n: [text, *quote.split("\n")] for n, text, quote in items}
    return {
        x["id"]: route({**x, "text": known[x["id"]][0]}, known[x["id"]])
        for x in data.get("items") or [] if isinstance(x, dict) and type(x.get("id")) is int and x["id"] in known
    }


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
    choices = choices[:CHOICES_MAX]
    way, second = item.get("way"), item.get("second")
    if len(choices) < 2 or way not in WAYS or way in ("problem", "ideas"):
        choices = either(line(item.get("text"), TEXT_MAX)) or choices
        if len(choices) >= 2 and way not in ("info", "talk", "choose") and either(line(item.get("text"), TEXT_MAX)):
            way, second, item = "choose", way, {**item, "next": ""}  # 낮이냐 저녁이냐처럼 답이 이미 적힌 안건
    if way not in WAYS or (way == "choose" and len(choices) < 2):
        way, second, item = UNSURE, "", {}
    fits = second in WAYS and second != way and (second != "choose" or len(choices) >= 2) and (way in ACTIVE or second in ACTIVE)
    if not fits:
        second = "choose" if way != "choose" and len(choices) >= 2 else "problem" if way == "ideas" else "ideas"
    return {
        "way": way, "second": second, "why": line(item.get("why"), 60),
        "next": line(item.get("next"), TEXT_MAX) if way in ("ideas", "info") else "",
        "choices": choices if "choose" in (way, second) else [],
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


# ---------------- 안건 하나를 펼치고 추려 한 줄로 남기는 공간 ----------------
# 쓸 수 있는 칸. 마인드맵은 칸이 하나(""), 비교는 답마다 좋은 점과 걱정되는 점, 의견은 네 칸
SIDES = {"problem": ("",), "ideas": ("",), "info": ("",), "choose": ("choice", "good", "worry"), "talk": ("mine", "why", "other", "give")}
SIDE_KO = {"choice": "답", "good": "좋은 점", "worry": "걱정되는 점", "mine": "내 생각", "why": "그렇게 생각하는 이유", "other": "상대가 걱정하는 점", "give": "양보할 수 있는 점"}
ENDS = {"problem": "풀고 싶은 문제", "ideas": "해 볼 아이디어", "choose": "고른 것과 이유", "info": "알아낸 것", "talk": "다음 회의에서 할 말"}
NOTES_MAX = 80


def centre(text: str, r: dict | None, way: str) -> str:
    return (r or {}).get("next") or text if way == "ideas" else text


def planted(text: str, quote: str | None, r: dict | None, way: str) -> dict:
    """처음 여는 공간. 회의에서 나온 말과 답을 미리 놓아 둔다."""
    if way == "choose":
        found = [("choice", c) for c in (r or {}).get("choices") or either(text)]
    elif way == "talk":
        found = []  # 누구의 어느 칸인지는 사용자가 안다
    else:
        found = [("", t) for t in said(quote, text)]
    return {"notes": [{"id": n, "text": t, "side": s, "under": None, "link": "", "source": "said"} for n, (s, t) in enumerate(found, start=1)], "line": ""}


def wrong(way: str, notes: list[dict]) -> bool:
    """가지가 없는 곳에 달렸거나, 이 유형에 없는 칸이면 True."""
    at: dict[int, dict] = {}
    for n in notes:  # 위 가지가 늘 앞에 온다
        up = at.get(n["under"]) if n["under"] is not None else None
        if n["id"] in at or n["side"] not in SIDES[way] or (n["under"] is not None and up is None):
            return True
        if way == "choose" and (n["side"] == "choice") != (up is None) or (up and way == "choose" and up["side"] != "choice"):
            return True
        at[n["id"]] = n
    return False


def outline(notes: list[dict]) -> str:
    """AI에 줄 글."""
    kids: dict[int | None, list[dict]] = {}
    for n in notes:
        kids.setdefault(n["under"], []).append(n)

    def walk(under: int | None, deep: int) -> list[str]:
        out = []
        for n in kids.get(under, []):
            name = f"{SIDE_KO[n['side']]}: " if n["side"] else "회의에서 나온 말: " if n["source"] == "said" else ""
            out += [f"{'  ' * deep}- {name}{n['text']}", *walk(n["id"], deep + 1)]
        return out

    return "\n".join(walk(None, 0))


def one_line(v, most: int = TEXT_MAX) -> str:
    return " ".join(v.split())[:most] if isinstance(v, str) else ""
