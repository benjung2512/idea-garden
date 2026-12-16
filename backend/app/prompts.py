"""prompts/ 폴더의 프롬프트 파일을 읽고 조립한다.

파일 형식 (prompts/README.md 참고):
  id, version, stage, question_type, task(이 프롬프트만의 지시), user_template({변수}),
  output_schema(JSON 스키마), fixed_questions(LLM이 모두 실패했을 때 보여 줄 고정 질문)
모든 프롬프트 앞에는 prompts/common.md(공통 규칙, 정원의 신선 말투)가 붙는다.
"""
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from app.llm.base import Prompt


@dataclass
class PromptSpec:
    id: str
    version: int
    stage: str
    question_type: str
    task: str
    user_template: str
    output_schema: dict | None = None
    fixed_questions: list[str] = field(default_factory=list)
    temperature: float = 0.7
    # question: {"question", "reason"} 형식으로 검증 / structured: 질문이 아닌 구조화 출력 (평가, 초안 등)
    kind: str = "question"
    # 종류별 고정 질문 (예: SCAMPER 유형별 한 개, Discover 갈래별 여러 개)
    fixed_map: dict[str, str | list[str]] = field(default_factory=dict)
    # 종류별 첫 질문 후보: 첫 질문은 AI 없이 이 중 하나를 무작위로 (예: Discover 갈래별 가벼운 여는 질문)
    openers: dict[str, list[str]] = field(default_factory=dict)


class PromptLibrary:
    def __init__(self, prompts_dir: Path):
        self.dir = prompts_dir
        self.common = (prompts_dir / "common.md").read_text(encoding="utf-8").strip()
        self.specs: dict[str, PromptSpec] = {}
        for f in sorted(prompts_dir.glob("*.yaml")):
            raw = yaml.safe_load(f.read_text(encoding="utf-8"))
            spec = PromptSpec(**raw)
            self.specs[spec.id] = spec

    def get(self, prompt_id: str) -> PromptSpec:
        return self.specs[prompt_id]

    def build(self, prompt_id: str, **variables) -> Prompt:
        spec = self.get(prompt_id)
        system = f"{self.common}\n\n## 이번 작업\n{spec.task.strip()}"
        user = spec.user_template.format(**variables).strip()
        return Prompt(
            prompt_id=spec.id,
            version=spec.version,
            system=system,
            user=user,
            temperature=spec.temperature,
        )
