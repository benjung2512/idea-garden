"""규칙 기반 라우터: config/routing.yaml을 읽어 question_type별 등급·프롬프트를 정한다."""
from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Route:
    question_type: str
    stage: str
    tier: str  # light | cheap | premium
    prompt: str | None

    @property
    def reason(self) -> str:
        return f"routing.yaml: {self.question_type}→{self.tier}"


class Router:
    def __init__(self, path: Path):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        self.routes = {
            qt: Route(qt, r["stage"], r["tier"], r.get("prompt"))
            for qt, r in (raw.get("routes") or {}).items()
        }

    def route(self, question_type: str) -> Route:
        if question_type not in self.routes:
            raise KeyError(f"라우팅 표에 없는 question_type: {question_type}")
        return self.routes[question_type]
