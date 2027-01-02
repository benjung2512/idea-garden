"""질문 파이프라인: 라우팅 → 프롬프트 조립 → LLM 호출 → 검증 → question_logs 저장.

LLM이 모두 실패하거나 검증을 통과하지 못하면 프롬프트 파일의 고정 질문으로 대신한다.
"""
import logging
import random
import re
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.services import decks
from app.deps import AppState
from app.llm.client import AllProvidersFailed
from app.models import Cluster, Idea, Mindmap, ProblemCard, ProblemDefinition, QuestionLog, Solution, User

log = logging.getLogger("questions")

# "답을 주지 않는다" 규칙의 간단 점검. 정교한 판별은 로그가 쌓인 뒤 다시 본다.
_ANSWER_PATTERNS = re.compile(r"(해결책은|방법은 .*입니다|추천합니다|만들어 보세요|하면 됩니다|해 보세요)")


def is_from_meeting(db: Session, target_type: str, target_id: int) -> bool:
    """이 질문이 다루는 글이 회의에서 나왔나."""
    row = db.get({"solution": Solution, "definition": ProblemDefinition, "cluster": Cluster, "cluster_set": Cluster, "card": ProblemCard, "idea": Idea, "mindmap": Mindmap}[target_type], target_id)
    if isinstance(row, Solution):
        row = db.get(ProblemDefinition, row.definition_id)
    if isinstance(row, ProblemDefinition):
        row = db.get(Cluster, row.cluster_id)
    if isinstance(row, (Cluster, ProblemCard)):
        row = db.get(Idea, row.idea_id) if row.idea_id else None
    return row is not None and row.from_meeting


def tier_for(db: Session, tier: str, target_type: str, target_id: int) -> str:
    """회의에서 나온 글은 입력을 학습에 쓰는 무료 AI로 보내지 않는다 (2026-12-30 사용자 결정: OpenAI로)."""
    if not is_from_meeting(db, target_type, target_id):
        return tier
    return "meeting_premium" if tier == "premium" else "meeting"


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


_PLAIN = {"어떻", "무엇", "언제", "어디", "누가", "누구", "우리", "그거", "이거", "저는", "그냥", "지금", "그래", "하는", "있는", "없는", "때문", "생각", "문제", "불편", "주제", "이번", "정말", "진짜", "같은", "같아"}


def names_it(question: str, about: str) -> bool:
    """주제나 자료에 나온 낱말을 하나라도 짚었나. 어느 글에나 나오는 말은 세지 않는다. 짚을 낱말이 없는 글이면 묻지 않는다."""
    stems = {w[:2] for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", about)} - _PLAIN
    return not stems or any(s in question for s in stems)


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
    fixed_pool: list[str] | None = None,
    about: str = "",
) -> Asked:
    """about이 있으면 거기 나온 낱말을 하나도 짚지 않은 질문은 한 번 더 만들게 한다 (어느 주제에나 맞는 질문 막기)."""
    route = state.router.route(question_type)
    spec = state.prompts.get(route.prompt)
    prompt = state.prompts.build(route.prompt, **variables)

    reason_parts = [route.reason]
    tier = tier_for(db, route.tier, target_type, target_id)
    data: dict | None = None
    provider, model = "fixed", "fixed_questions"
    tokens_in = tokens_out = 0
    cost = 0.0

    for attempt in (1, 2):  # 검증 실패 시 한 번 더
        try:
            res = await state.llm.generate(prompt, tier, spec.output_schema)
        except AllProvidersFailed as e:
            reason_parts += e.notes
            break
        reason_parts += res.route_notes
        tokens_in += res.tokens_in
        tokens_out += res.tokens_out
        cost += res.cost_estimate
        problem = validate_question(res.data, previous_questions)
        if problem is None and attempt == 1 and about and not names_it(res.data["question"], about):
            problem = "주제의 낱말이 없음"
        if problem is None:
            data, provider, model = res.data, res.provider, res.model
            break
        reason_parts.append(f"검증 실패({attempt}): {problem}")

    used_fallback = data is None
    if used_fallback:
        data = {
            "question": pick_fixed(fixed_pool or spec.fixed_questions, previous_questions, fixed_index),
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


# 막힌 질문을 바꾸는 방법: way → AI에 줄 설명. AI가 안 될 때의 질문은 prompts/unstick.yaml
UNSTICK = {
    "scene": "가장 최근에 겪은 장면 하나로 좁혀 묻는다. 언제, 어디서, 누구와 있었는지 가운데 하나를 떠올리게 한다",
    "flip": "지금 당연하게 여기는 것을 뒤집어 묻는다. 그렇지 않은 사람이나 그렇지 않았던 때를 떠올리게 한다",
    "who": "이 문제를 겪는 한 사람을 떠올리게 한다. 이름 대신 나이, 하는 일, 겪는 때가 나오게 한다",
    "need": "앱이나 방법이 아니라 그 사람이 바라는 상태를 떠올리게 한다",
    "insight": "그 사람이 바라는 대로 하려다 멈추는 지점 하나를 떠올리게 한다",
    "hmw_text": "적은 사람·바라는 것·막는 것을 이어, 무엇이 달라지면 되는지 한 가지로 좁히게 한다. 너무 넓으면 좁히고, 답이 이미 정해져 있으면 한 칸 넓힌다",
}


async def ask_unstick(
    db: Session, state: AppState, user: User, target_type: str, target_id: int, topic: str, notes: str, stuck: str, ways: tuple[str, ...],
) -> QuestionLog:
    """막힌 질문 하나를 이 주제에 맞춘 더 쉬운 질문으로. 다시 누르면 ways의 다음 방법으로 바꾼다."""
    kind = "unstick_discover" if target_type == "idea" else "unstick_define"
    had = [
        q for q in db.scalars(
            select(QuestionLog).where(
                QuestionLog.user_id == user.id, QuestionLog.question_type == kind, QuestionLog.target_type == target_type, QuestionLog.target_id == target_id,
            ).order_by(QuestionLog.id)
        ) if (q.raw_output or {}).get("stuck") == stuck
    ]
    way = ways[len(had) % len(ways)]
    asked = await ask(
        db, state, user, kind, target_type, target_id,
        {"topic": topic, "stuck": stuck, "how": UNSTICK[way], "notes": notes or "(없음)"},
        f"[막힘 {way}] {stuck}", previous_questions=[stuck, *(q.question_text for q in had)],
        fixed_pool=state.prompts.get("unstick").fixed_map[way], about=f"{topic}\n{notes}",
    )
    asked.log.raw_output = {**(asked.log.raw_output or {}), "way": way, "stuck": stuck}
    return asked.log


async def generate_structured(
    db: Session,
    state: AppState,
    user: User,
    question_type: str,
    target_type: str,
    target_id: int,
    variables: dict,
    context_summary: str,
    validator: Callable[[dict], str | None],
    tier: str | None = None,
    keep_output: bool = True,
) -> tuple[dict | None, QuestionLog | None]:
    """질문이 아닌 구조화 출력 (판별, 평가 점수, 문제 정의 초안, 가정, 한 문장 카드 ...).

    검증 실패 시 한 번 더 부르고, 그래도 안 되면 (None, None)을 돌려준다 → 화면은 사용자 직접 작성으로.
    tier를 주면 라우팅 표 대신 그 등급으로 부른다. keep_output=False면 AI가 돌려준 글을 기록에 남기지 않는다(회의).
    성공하면 question_logs에 question_text="" 로 남긴다 (하루 질문 한도에는 세지 않음).
    """
    route = state.router.route(question_type)
    spec = state.prompts.get(route.prompt)
    prompt = state.prompts.build(route.prompt, **variables)
    tier = tier or tier_for(db, route.tier, target_type, target_id)
    if tier.startswith("meeting") and target_type == "mindmap":
        keep_output = False  # 회의 글에서 뽑은 문장은 맵에만 둔다. 맵을 지우면 함께 없어지게
    notes = [route.reason]
    tokens_in = tokens_out = 0
    cost = 0.0
    good = last = None
    for attempt in (1, 2):
        try:
            res = await state.llm.generate(prompt, tier, spec.output_schema)
        except AllProvidersFailed as e:
            notes += e.notes
            log.info("%s 실패: %s", question_type, e.notes)
            break
        notes += res.route_notes
        tokens_in += res.tokens_in
        tokens_out += res.tokens_out
        cost += res.cost_estimate
        last = res
        problem = validator(res.data)
        if problem is None:
            good = res.data
            break
        notes.append(f"검증 실패({attempt}): {problem}")
        log.info("%s 검증 실패: %s", question_type, problem)
    if good is None and not cost:
        return None, None
    # 쓸 수 없는 답이어도 돈이 나갔으면 남긴다. 그래야 충전액을 얼마나 썼는지가 맞는다
    reason = good.get("reason") if good else None
    qlog = QuestionLog(
        user_id=user.id,
        stage=route.stage,
        question_type=question_type if good else f"{question_type}_failed",
        target_type=target_type,
        target_id=target_id,
        context_summary=context_summary,
        prompt_id=spec.id,
        prompt_version=spec.version,
        model_provider=last.provider,
        model_name=last.model,
        route_reason=" | ".join(notes),
        question_text="",
        reason_text=reason if isinstance(reason, str) and keep_output else None,
        raw_output=good if keep_output else None,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        cost_estimate=cost,
    )
    db.add(qlog)
    db.commit()
    db.refresh(qlog)
    return (good, qlog) if good else (None, None)


def _validate_solution_detect(data: dict) -> str | None:
    return None if isinstance(data.get("is_solution_form"), bool) else "is_solution_form 없음"


async def classify_solution_form(
    db: Session, state: AppState, user: User, card_id: int, card_text: str
) -> bool | None:
    """해결책형 입력 감지. 베타는 Flash에 맡기고 결과를 라벨 데이터로 question_logs에 남긴다.

    판별에 실패하면 None (그 경우 concrete 질문으로 진행).
    """
    data, _ = await generate_structured(
        db, state, user, "solution_detect", "card", card_id,
        {"card_text": card_text}, card_text, _validate_solution_detect,
    )
    return data["is_solution_form"] if data else None


SCAMPER_TYPES = ("substitute", "combine", "adapt", "modify", "put_to_other_use", "eliminate", "reverse")


async def ask_scamper(
    db: Session,
    state: AppState,
    user: User,
    definition_id: int,
    types: list[str],
    count: int,
    variables: dict,
    context_summary: str,
) -> list[QuestionLog]:
    """SCAMPER 카드 여러 장을 한 번의 호출로 만든다. types 가운데 이 문제에 가장 잘 맞는 것을 AI가 count개 골라 그 순서로 낸다."""
    fixed = state.prompts.get(state.router.route("scamper").prompt).fixed_map

    def read(data: dict | None) -> tuple[list[str], dict[str, str], dict[str, str], None]:
        made: dict[str, str] = {}
        for c in (data or {}).get("cards") or []:
            t, q = (c.get("type"), c.get("question")) if isinstance(c, dict) else (None, None)
            if t in types and t not in made and validate_question({"question": q}) is None:
                made[t] = q.strip()
        return [*made, *(t for t in types if t not in made)][:count], made, fixed, None

    return await ask_card_set(
        db, state, user, "scamper", definition_id, {"types": ", ".join(types), "count": count, **variables}, context_summary, read
    )


async def ask_widen(
    db: Session, state: AppState, user: User, definition_id: int, variables: dict, context_summary: str, left: list[str],
) -> list[QuestionLog]:
    """발전 '생각 넓히기': 아직 안 쓴 묶음(left) 가운데 풀 문제에 맞는 것을 AI가 고르고, 그 질문을 사용자의 말로 다시 쓴다.

    정해 둔 질문은 AI가 안 될 때만 쓰고, 그때는 어느 문제에나 무리 없는 '생각 정리' 묶음으로 묻는다.
    """
    listed = "\n".join(f"[{k}] {decks.DECKS[k]['need']} (순서: {decks.order_rule(k)})\n{decks.listed(decks.DECKS[k]['cards'])}" for k in left)

    def read(data: dict | None) -> tuple[list[str], dict[str, str], dict[str, str], str]:
        way = (data or {}).get("deck")
        if way not in left:
            way, data = ("think" if "think" in left else left[0]), None
        cards = decks.DECKS[way]["cards"]
        dealt = decks.deal(data, cards, len(cards), decks.DECKS[way].get("in_order", False))
        return [c["name"] for c in dealt], {c["name"]: c["ask"] for c in dealt if not c["fixed"]}, {c["name"]: c["ask"] for c in dealt}, way

    return await ask_card_set(db, state, user, "widen", definition_id, {"decks": listed, **variables}, context_summary, read)


async def ask_card_set(
    db: Session,
    state: AppState,
    user: User,
    question_type: str,
    definition_id: int,
    variables: dict,
    context_summary: str,
    read: Callable[[dict | None], tuple[list[str], dict[str, str], dict[str, str], str | None]],
) -> list[QuestionLog]:
    """문제 정의 하나에 대한 질문 카드 여러 장(유형별 한 장)을 한 번의 호출로 만든다.

    빠지거나 검증에 실패한 카드는 그 유형의 고정 질문으로 채운다. 토큰·비용은 첫 카드에 기록한다.
    """
    route = state.router.route(question_type)
    spec = state.prompts.get(route.prompt)
    prompt = state.prompts.build(route.prompt, **variables)
    tier = tier_for(db, route.tier, "definition", definition_id)
    notes = [route.reason]
    data: dict | None = None
    provider, model = "fixed", "fixed_questions"
    tokens_in = tokens_out = 0
    cost = 0.0
    try:
        res = await state.llm.generate(prompt, tier, spec.output_schema)
        notes += res.route_notes
        provider, model = res.provider, res.model
        tokens_in, tokens_out, cost = res.tokens_in, res.tokens_out, res.cost_estimate
        data = res.data
    except AllProvidersFailed as e:
        notes += e.notes
    types, by_type, asks, deck = read(data)  # (낼 순서, AI가 만든 질문, 정해 둔 질문, 묶음)

    logs = []
    for i, t in enumerate(types):
        fixed = t not in by_type
        qlog = QuestionLog(
            user_id=user.id,
            stage=route.stage,
            question_type=question_type,
            target_type="definition",
            target_id=definition_id,
            context_summary=context_summary,
            prompt_id=spec.id,
            prompt_version=spec.version,
            model_provider="fixed" if fixed else provider,
            model_name="fixed_questions" if fixed else model,
            route_reason=" | ".join(notes + (["→ 고정 질문"] if fixed else [])),
            question_text=asks.get(t, "다르게 바꿔 본다면 어떻게 할 수 있을까요?") if fixed else by_type[t],
            reason_text=None,
            raw_output={"type": t, **({"deck": deck} if deck else {})},
            tokens_in=tokens_in if i == 0 else 0,
            tokens_out=tokens_out if i == 0 else 0,
            cost_estimate=cost if i == 0 else 0.0,
        )
        db.add(qlog)
        logs.append(qlog)
    db.commit()
    for q in logs:
        db.refresh(q)
    return logs
