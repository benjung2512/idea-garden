"""안건을 펼칠 때 한 장씩 넘겨 보는 카드. 묶음과 질문은 config/decks.yaml 한곳에 있다.

카드 = {name, ask: 안건에 맞춘 질문, example: 눌러서 담을 수 있는 예(없으면 빈 글), fixed: 정해 둔 질문 그대로인가}
"""
import re
from pathlib import Path

import yaml

DECKS: dict[str, dict] = yaml.safe_load((Path(__file__).resolve().parents[2] / "config" / "decks.yaml").read_text(encoding="utf-8"))
HAND = 3  # 큰 묶음은 이만큼씩 나눠 만든다


def size(way: str) -> int:
    return len(DECKS[way]["cards"])


def hand(way: str, had: int) -> list[dict]:
    """다음에 만들 카드들. 다 만들었으면 빈 목록."""
    cards = DECKS[way]["cards"]
    return cards[had:] if len(cards) <= HAND + 1 else cards[had : had + HAND]


def listed(want: list[dict]) -> str:
    return "\n".join(f"- {c['name']}: {c['ask']}" for c in want)


def deal(data: dict | None, want: list[dict]) -> list[dict]:
    """AI가 빠뜨렸거나 묻는 말이 아닌 카드는 정해 둔 질문으로 채운다."""
    def line(v, most: int) -> str:
        return " ".join(v.split())[:most] if isinstance(v, str) else ""

    def key(v) -> str:
        return re.sub(r"\W", "", v) if isinstance(v, str) else ""

    got = {key(c.get("name")): c for c in (data or {}).get("cards") or [] if isinstance(c, dict)}
    out = []
    for c in want:
        mine = got.get(key(c["name"]), {})
        ask = line(mine.get("ask"), 120)
        ok = ask.endswith("?")
        out.append({"name": c["name"], "ask": ask if ok else c["ask"], "example": line(mine.get("example"), 200) if ok else "", "fixed": not ok})
    return out
