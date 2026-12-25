"""고른 가지 → 고른 주제 설명 한두 문장, "어떤 문제를 풀고 싶나요?"에 넣어 볼 문장 몇 개.

AI에는 고른 가지의 이름과 거기 딸린 글에서 줄인 문장 두엇만 보낸다. 쓸 만한 문장이 없으면 빈 목록을 돌려준다.
"""
import re

from app.services.mindmap.keywords import _bigrams, _counts_right, gist
from app.services.mindmap.parse import Node

MOST = 3
HMW_MAX = 90
WHO_MAX = 40
ABOUT_MAX = 140
_LINES = 3  # 가지 하나에서 보내는 줄 수 (이름 포함)
_FRAME = re.compile(r"^어떻게 하면\s+|할 수 있을까\?$|수 있을까\?$")


def outline(ideas: list[tuple[str, str | None]]) -> str:
    """(가지 이름, 근거가 된 글) → AI가 볼 줄."""
    return "\n".join("- " + " / ".join(gist(Node(text, units=[note] if note else []), _LINES)) for text, note in ideas)


def about(data: dict | None, source: str) -> str | None:
    """고른 생각이 어떤 내용인지 한두 문장. 맵에 있는 말로 된 것만 쓴다."""
    text = (data or {}).get("about")
    text = " ".join(text.split()) if isinstance(text, str) else ""
    words = _bigrams(text)
    # 풀이말("~이야기예요")은 맵에 없으니 절반보다 조금 덜 겹쳐도 받는다
    grounded = words and len(words & _bigrams(source)) * 5 >= len(words) * 2 and _counts_right(text, source)
    return text if grounded and 10 <= len(text) <= ABOUT_MAX else None


def pick(data: dict | None, topic: str, source: str) -> list[dict]:
    """맵에 있는 이야기로 된 문장만 남긴다."""
    out: list[dict] = []
    words = _bigrams(source)
    items = (data or {}).get("problems")
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict) or not isinstance(item.get("hmw"), str):
            continue
        hmw = " ".join(item["hmw"].split())
        if not hmw.startswith("어떻게 하면 ") or not hmw.endswith("있을까?") or len(hmw) > HMW_MAX:
            continue
        said = _FRAME.sub("", hmw)
        if len(_bigrams(said.replace(topic, " ")) & words) < 2 or not _counts_right(said, source):
            continue  # 주제 이름만 끼웠거나, 맵에 없는 이야기거나, 없는 숫자를 지어냄
        if any(hmw == p["hmw"] for p in out):
            continue
        who = " ".join(item["who"].split()).strip(" .") if isinstance(item.get("who"), str) else ""
        out.append({"hmw": hmw, "who": who if 2 <= len(who) <= WHO_MAX and _bigrams(who) & words else None})
    return out[:MOST]
