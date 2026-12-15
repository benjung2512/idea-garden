"""질문 파이프라인: 라우팅 → 프롬프트 조립 → LLM 호출 → 검증 → question_logs 저장.

LLM이 모두 실패하거나 검증을 통과하지 못하면 프롬프트 파일의 고정 질문으로 대신한다.
"""
import logging
import random
import re
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.deps import AppState
from app.llm.client import AllProvidersFailed
from app.models import QuestionLog, User

log = logging.getLogger("questions")

# "답을 주지 않는다" 규칙의 간단 점검. 정교한 판별은 로그가 쌓인 뒤 다시 본다.
_ANSWER_PATTERNS = re.compile(r"(해결책은|방법은 .*입니다|추천합니다|만들어 보세요|하면 됩니다|해 보세요)")


@dataclass
class Asked:
    log: QuestionLog
    used_fallback: bool


def validate_question(data: dict, previous: list[str] | None = None) -> str | None:
    """문제가 있으면 이유 문자열, 괜찮으면 None."""
    q = data.get("question")
    if not isinstance(q, str) or not q.strip():
        return "question 없음"
    q = q.strip()
    if len(q) > 200:
        return "질문이 너무 김"
    if q.count("?") > 1:
        return "질문이 둘 이상"
    if _ANSWER_PATTERNS.search(q):
        return "답이나 해결책을 줌"
    if previous and any(_norm(q) == _norm(p) for p in previous):
        return "이전 질문 반복"
    return None


def _norm(s: str) -> str:
    return re.sub(r"[\s?.!,]", "", s)


def pick_fixed(fixed: list[str], previous: list[str] | None = None, index: int | None = None) -> str:
    unused = [q for q in fixed if q not in (previous or [])] or fixed
    if index is not None and index < len(fixed) and fixed[index] not in (previous or []):
        return fixed[index]
    return random.choice(unused) if unused else "조금 더 이야기해 줄래요?"


async def ask(
    db: Session,
    state: AppState,
    user: User,
    question_type: str,
    target_type: str,
    target_id: int,
    variables: dict,
    context_summary: str,
    previous_questions: list[str] | None = None,
    fixed_index: int | None = None,
) -> Asked:
    route = state.router.route(question_type)
    spec = state.prompts.get(route.prompt)
    prompt = state.prompts.build(route.prompt, **variables)

    reason_parts = [route.reason]
    data: dict | None = None
    provider, model = "fixed", "fixed_questions"
    tokens_in = tokens_out = 0
    cost = 0.0

    for attempt in (1, 2):  # 검증 실패 시 한 번 더
        try:
            res = await state.llm.generate(prompt, route.tier, spec.output_schema)
        except AllProvidersFailed as e:
            reason_parts += e.notes
            break
        reason_parts += res.route_notes
        tokens_in += res.tokens_in
        tokens_out += res.tokens_out
        cost += res.cost_estimate
        problem = validate_question(res.data, previous_questions)
        if problem is None:
            data, provider, model = res.data, res.provider, res.model
            break
        reason_parts.append(f"검증 실패({attempt}): {problem}")

    used_fallback = data is None
    if used_fallback:
        data = {
            "question": pick_fixed(spec.fixed_questions, previous_questions, fixed_index),
            "reason": "고정 질문",
        }
        reason_parts.append("→ 고정 질문")

    qlog = QuestionLog(
        user_id=user.id,
        stage=route.stage,
        question_type=question_type,
        target_type=target_type,
        target_id=target_id,
        context_summary=context_summary,
        prompt_id=spec.id,
        prompt_version=spec.version,
        model_provider=provider,
        model_name=model,
        route_reason=" | ".join(reason_parts),
        question_text=data["question"].strip(),
        reason_text=data.get("reason"),
        raw_output=data,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        cost_estimate=cost,
    )
    db.add(qlog)
    db.commit()
    db.refresh(qlog)
    return Asked(qlog, used_fallback)


async def classify_solution_form(
    db: Session, state: AppState, user: User, card_id: int, card_text: str
) -> bool | None:
    """해결책형 입력 감지. 베타는 Flash에 맡기고 결과를 라벨 데이터로 question_logs에 남긴다.

    판별에 실패하면 None (그 경우 concrete 질문으로 진행).
    """
    route = state.router.route("solution_detect")
    spec = state.prompts.get(route.prompt)
    prompt = state.prompts.build(route.prompt, card_text=card_text)
    try:
        res = await state.llm.generate(prompt, route.tier, spec.output_schema)
    except AllProvidersFailed as e:
        log.info("solution_detect 실패: %s", e.notes)
        return None
    value = res.data.get("is_solution_form")
    if not isinstance(value, bool):
        return None
    db.add(
        QuestionLog(
            user_id=user.id,
            stage=route.stage,
            question_type="solution_detect",
            target_type="card",
            target_id=card_id,
            context_summary=card_text,
            prompt_id=spec.id,
            prompt_version=spec.version,
            model_provider=res.provider,
            model_name=res.model,
            route_reason=" | ".join([route.reason, *res.route_notes]),
            question_text="",  # 질문이 아닌 판별 로그
            reason_text=res.data.get("reason"),
            raw_output=res.data,
            tokens_in=res.tokens_in,
            tokens_out=res.tokens_out,
            cost_estimate=res.cost_estimate,
        )
    )
    db.commit()
    return value
