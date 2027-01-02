"""회의 글에서 못 정한 것을 찾고 상황을 맞게 판단하는지 실제 모델로 잰다.

실행 (backend/ 에서, OPENAI_API_KEY가 있어야 함. 한 번에 모델을 --times번 부른다):
  python -m scripts.check_ways "정답표와 대본.txt" --times 3
글 파일은 "[대본]" 뒤의 "00:01 이름: 말" 줄만 읽는다. 정답은 prompts/eval/meeting_ways.yaml.
"""
import argparse
import asyncio
import re
import time
from datetime import date
from pathlib import Path

import yaml

from app.core.config import get_settings
from app.services import meeting


def grade(found: list[meeting.Found], answers: list[dict]) -> list[tuple[str, str, str]]:
    """(안건, 판단한 상황, 결과)."""
    rows = []
    opens = [f for f in found if f.kind == "open"]
    for a in answers:
        hit = next((f for f in opens if any(w in f.text for w in a["words"])), None)
        way = hit.route["way"] if hit else "-"
        rows.append((a["name"], way, "못 찾음" if hit is None else "맞음" if way in a["ways"] else "틀림"))
    return rows


def script(text: str) -> list[str]:
    said = re.findall(r"^\d\d:\d\d (.+)$", text.split("[대본]", 1)[-1], re.MULTILINE)
    return meeting.to_lines("\n".join(said))


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("file", type=Path)
    ap.add_argument("--times", type=int, default=3)
    args = ap.parse_args()
    from app.deps import build_state

    settings = get_settings()
    settings.embedder = "fake"
    state = build_state(settings)
    state.llm.spent_this_month = lambda _p: 0.0  # 시험은 DB 없이
    key = yaml.safe_load((settings.prompts_dir / "eval" / "meeting_ways.yaml").read_text(encoding="utf-8"))
    lines, held_on = script(args.file.read_text(encoding="utf-8")), date.fromisoformat(key["held_on"])
    spec = state.prompts.get("meeting_items")
    right = total = 0
    for n in range(args.times):
        prompt = state.prompts.build(spec.id, held_on=key["held_on"], people=", ".join(key["people"]), lines=meeting.numbered(lines))
        start = time.monotonic()
        res = await state.llm.generate(prompt, "meeting", spec.output_schema)
        found = meeting.pick(res.data, lines, held_on, key["people"])
        print(f"\n{n + 1}번째 ({res.provider}:{res.model}, {time.monotonic() - start:.0f}초)")
        for name, way, result in grade(found, key["open"]):
            total += 1
            right += result == "맞음"
            print(f"  {name}: {way} → {result}")
        for f in found:
            if f.kind == "open":
                print(f"    · {f.text} | {f.route}")
    print(f"\n맞음 {right}/{total}")


if __name__ == "__main__":
    asyncio.run(main())
