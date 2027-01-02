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


def hand(way: str, had: list[str]) -> tuple[list[dict], int]:
    """(아직 안 낸 카드들, 그중 이번에 낼 장수)."""
    left = [c for c in DECKS[way]["cards"] if c["name"] not in had]
    return left, len(left) if size(way) <= HAND + 1 else min(HAND, len(left))


def order_rule(way: str) -> str:
    return "적힌 순서대로 모두" if DECKS[way].get("in_order") else "안건에 가장 잘 맞는 것부터"


def listed(want: list[dict]) -> str:
    return "\n".join(f"- {c['name']}: {c['ask']}" for c in want)


def deal(data: dict | None, left: list[dict], count: int, in_order: bool = False) -> list[dict]:
    """AI가 잘 맞는다고 본 순서로 count장. 모자라거나 묻는 말이 아닌 카드는 뒤에 정해 둔 질문으로 채운다. in_order면 묶음에 적힌 순서를 지킨다."""
    def line(v, most: int) -> str:
        return " ".join(v.split())[:most] if isinstance(v, str) else ""

    def key(v) -> str:
        return re.sub(r"\W", "", v) if isinstance(v, str) else ""

    known = {key(c["name"]): c for c in left}
    made: dict[str, dict] = {}
    for c in (data or {}).get("cards") or []:
        k = key(c.get("name")) if isinstance(c, dict) else ""
        ask = line(c.get("ask"), 120) if k else ""
        if k in known and k not in made and ask.endswith("?"):
            made[k] = {"name": known[k]["name"], "ask": ask, "example": line(c.get("example"), 200), "fixed": False}
    out = list(made.values())[:count]
    out += [{"name": c["name"], "ask": c["ask"], "example": "", "fixed": True} for k, c in known.items() if k not in made][: count - len(out)]
    if in_order:
        names = [c["name"] for c in left]
        out.sort(key=lambda c: names.index(c["name"]))
    return out
