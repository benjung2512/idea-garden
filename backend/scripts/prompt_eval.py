"""프롬프트 시험: prompts/eval/의 예시 입력을 실제 모델에 돌려 결과를 표로 본다.

실행 (backend/ 에서, .env에 키가 있어야 함):
  python -m scripts.prompt_eval concrete
  python -m scripts.prompt_eval solution_detect --tier cheap
  python -m scripts.prompt_eval 5whys --provider openai   # 특정 제공사만
결과는 prompts/eval/results/<prompt>_v<버전>_<시각>.jsonl 로 저장된다.
"""
import argparse
import asyncio
import json
import time
from pathlib import Path

import yaml

from app.core.config import get_settings
from app.llm.client import AllProvidersFailed
from app.services.questions import validate_question


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("prompt")
    ap.add_argument("--tier", default=None)
    ap.add_argument("--provider", default=None, help="gemini 또는 openai만 쓰기")
    args = ap.parse_args()

    settings = get_settings()
    from app.deps import build_state

    settings.embedder = "fake"
    state = build_state(settings)
    spec = state.prompts.get(args.prompt)
    route = state.router.route(spec.question_type)
    tier = args.tier or route.tier
    if args.provider:
        for t in state.llm.config.tiers:
            state.llm.config.tiers[t] = [e for e in state.llm.config.tiers[t] if e["provider"] == args.provider]
    state.llm.spent_this_month = lambda _p: 0.0  # 시험은 DB 없이

    cases = yaml.safe_load((settings.prompts_dir / "eval" / f"{args.prompt}.yaml").read_text(encoding="utf-8"))
    out_dir = settings.prompts_dir / "eval" / "results"
    out_dir.mkdir(exist_ok=True)
    out = out_dir / f"{spec.id}_v{spec.version}_{time.strftime('%Y%m%d-%H%M%S')}.jsonl"
    correct = total = 0
    with out.open("w", encoding="utf-8") as f:
        for case in cases["cases"]:
            prompt = state.prompts.build(spec.id, **case["input"])
            try:
                res = await state.llm.generate(prompt, tier, spec.output_schema)
                data, who = res.data, f"{res.provider}:{res.model}"
            except AllProvidersFailed as e:
                data, who = {"error": e.notes}, "실패"
            row = {"input": case["input"], "output": data, "model": who}
            if "expected" in case:
                total += 1
                ok = data.get("is_solution_form") == case["expected"]
                correct += ok
                row["correct"] = ok
            elif "question" in data:
                row["validation"] = validate_question(data) or "ok"
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            print(f"[{who}] {list(case['input'].values())[0]!s:.40} → {data.get('question') or data}")
    if total:
        print(f"\n정답 일치: {correct}/{total} ({correct / total:.0%})")
    print(f"저장: {out}")


if __name__ == "__main__":
    asyncio.run(main())
