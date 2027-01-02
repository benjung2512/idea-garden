"""Develop: 사용자가 해결책을 먼저 직접 쓰고, 막히면 '생각 넓히기' 질문이나 SCAMPER 카드를 받는다. 중복 해결책은 임베딩으로 묶는다."""
import random

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.common import get_state, own_question, safe_embed
from app.core.db import get_db
from app.core.limits import check_daily_limit
from app.core.security import current_user
from app.deps import AppState
from app.ml.embedder import cosine
from app.models import Cluster, Idea, ProblemDefinition, QuestionLog, Solution, User
from app.schemas import (
    QuestionOut,
    ScamperIn,
    SolutionGroup,
    SolutionIn,
    SolutionOut,
    SolutionPatch,
)
from app.services import decks
from app.services.questions import SCAMPER_TYPES, ask_scamper, ask_widen

router = APIRouter(tags=["develop"])

GROUP_THRESHOLD = 0.85  # 이 이상 비슷하면 같은 아이디어로 본다 (e5 기준, 실측 후 조정)


def own_definition(db: Session, user: User, definition_id: int) -> ProblemDefinition:
    d = db.get(ProblemDefinition, definition_id)
    if d is None or d.user_id != user.id:
        raise HTTPException(404, "풀 문제를 찾을 수 없어요")
    return d


def own_solution(db: Session, user: User, solution_id: int) -> Solution:
    s = db.get(Solution, solution_id)
    if s is None or s.user_id != user.id:
        raise HTTPException(404, "아이디어를 찾을 수 없어요")
    return s


def definition_text(d: ProblemDefinition) -> str:
    if d.source in ("mindmap", "quick"):  # 필요·인사이트 문장을 따로 쓰지 않은 문제
        return f"{d.who}의 문제: {d.need}. {d.insight}"
    return f"{d.who}는 {d.need}이 필요하다. 왜냐하면 {d.insight}"


def _solutions(db: Session, definition_id: int) -> list[Solution]:
    return list(
        db.scalars(select(Solution).where(Solution.definition_id == definition_id).order_by(Solution.id)).all()
    )


@router.get("/definitions/{definition_id}/solutions", response_model=list[SolutionOut])
def list_solutions(definition_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    own_definition(db, user, definition_id)
    return _solutions(db, definition_id)


@router.post("/definitions/{definition_id}/solutions", response_model=SolutionOut)
def add_solution(
    definition_id: int,
    body: SolutionIn,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    d = own_definition(db, user, definition_id)
    text = body.text.strip()
    scamper_type = body.scamper_type
    if body.question_log_id:
        q = own_question(db, user, body.question_log_id)
        if q.question_type not in ("scamper", "widen") or q.target_type != "definition" or q.target_id != d.id:
            raise HTTPException(400, "이 문제의 질문이 아니에요")
        if q.question_type == "scamper":
            scamper_type = scamper_type or (q.raw_output or {}).get("type")
        # 카드에 답한 것으로도 기록 (좋은 질문 판별 재료)
        from app.api.questions import record_answer

        record_answer(q, text)
    s = Solution(
        definition_id=d.id,
        user_id=user.id,
        text=text,
        scamper_type=scamper_type,
        question_log_id=body.question_log_id,
        embedding=safe_embed(state, text),
    )
    db.add(s)
    db.commit()
    return s


@router.patch("/solutions/{solution_id}", response_model=SolutionOut)
def edit_solution(
    solution_id: int,
    body: SolutionPatch,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    s = own_solution(db, user, solution_id)
    s.text = body.text.strip()
    s.embedding = safe_embed(state, s.text)
    db.commit()
    return s


@router.delete("/solutions/{solution_id}", status_code=204)
def delete_solution(solution_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    from app.models import SolutionScore, SolutionTest

    s = own_solution(db, user, solution_id)
    score = db.get(SolutionScore, s.id)
    if score:
        db.delete(score)
    for t in db.scalars(select(SolutionTest).where(SolutionTest.solution_id == s.id)).all():
        db.delete(t)
    db.delete(s)
    db.commit()


# ---------------- SCAMPER ----------------


@router.get("/definitions/{definition_id}/scamper", response_model=list[QuestionOut])
def scamper_list(definition_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    own_definition(db, user, definition_id)
    return db.scalars(
        select(QuestionLog)
        .where(
            QuestionLog.question_type == "scamper",
            QuestionLog.target_type == "definition",
            QuestionLog.target_id == definition_id,
        )
        .order_by(QuestionLog.id)
    ).all()


@router.post("/definitions/{definition_id}/scamper", response_model=list[QuestionOut])
async def scamper_cards(
    definition_id: int,
    body: ScamperIn,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    """SCAMPER 카드 3~4장. 아직 안 받은 유형을 먼저 고른다."""
    d = own_definition(db, user, definition_id)
    check_daily_limit(db, user.id, state.settings.daily_ai_question_limit)
    used = {(q.raw_output or {}).get("type") for q in scamper_list(definition_id, db, user)}
    fresh = [t for t in SCAMPER_TYPES if t not in used]
    rest = [t for t in SCAMPER_TYPES if t in used]
    random.shuffle(rest)
    types = fresh if len(fresh) >= body.count else (fresh + rest)[: body.count]  # 무엇부터 낼지는 AI가 문제에 맞춰 고른다
    sols = _solutions(db, d.id)
    sol_text = "\n".join(f"- {s.text}" for s in sols[-10:]) or "(아직 없음)"
    variables = {"definition": definition_text(d), "hmw": d.hmw_text, "solutions": sol_text}
    summary = f"[정의] {variables['definition']}\n[HMW] {d.hmw_text}\n[해결책]\n{sol_text}"
    return await ask_scamper(db, state, user, d.id, types, body.count, variables, summary)


@router.post("/definitions/{definition_id}/widen", response_model=list[QuestionOut])
async def widen_questions(
    definition_id: int,
    more: bool = False,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    """'생각 넓히기' 질문. 이 풀 문제에 맞는 묶음을 AI가 골라 사용자의 말로 다시 쓴 것이고, 만든 것은 저장해 둔다.

    다 보고 more로 부르면 아직 안 쓴 묶음에서 더 만든다. 하루 질문 한도는 새로 만들 때만 본다.
    """
    d = own_definition(db, user, definition_id)
    saved = [
        q for q in db.scalars(
            select(QuestionLog)
            .where(QuestionLog.question_type == "widen", QuestionLog.target_type == "definition", QuestionLog.target_id == d.id)
            .order_by(QuestionLog.id)
        ).all()
        if (q.raw_output or {}).get("deck")  # 정해 둔 질문을 돌려 쓰던 때의 것은 쓰지 않는다
    ]
    good = {q.raw_output["deck"] for q in saved if q.model_provider != "fixed"}
    made = [q for q in saved if q.raw_output["deck"] in good]  # AI가 안 돼서 정해 둔 질문만 나온 묶음은 다음에 다시 만든다
    left = [k for k in decks.DECKS if k not in good]
    if made and not (more and left):
        return made
    check_daily_limit(db, user.id, state.settings.daily_ai_question_limit)
    topic = db.scalar(select(Idea.raw_text).join(Cluster, Cluster.idea_id == Idea.id).where(Cluster.id == d.cluster_id)) or d.need
    variables = {"topic": topic, "definition": definition_text(d), "hmw": d.hmw_text}
    summary = f"[정의] {variables['definition']}\n[HMW] {d.hmw_text}"
    return made + await ask_widen(db, state, user, d.id, variables, summary, left)


# ---------------- 중복 해결책 정리 (light) ----------------


def group_solutions(solutions: list[Solution], threshold: float = GROUP_THRESHOLD) -> None:
    """탐욕적 군집: 앞에서부터 기존 묶음 대표와 충분히 비슷하면 그 묶음에, 아니면 새 묶음.

    group_id = 묶음 대표(가장 먼저 쓴) 아이디어 id.
    """
    reps: list[Solution] = []
    for s in solutions:
        s.group_id = None
        if not s.embedding:
            s.group_id = s.id
            continue
        best, best_sim = None, threshold
        for r in reps:
            sim = cosine(s.embedding, r.embedding)
            if sim >= best_sim:
                best, best_sim = r, sim
        if best is None:
            reps.append(s)
            s.group_id = s.id
        else:
            s.group_id = best.id


@router.post("/definitions/{definition_id}/solutions/group", response_model=list[SolutionGroup])
def group(
    definition_id: int,
    threshold: float = GROUP_THRESHOLD,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    own_definition(db, user, definition_id)
    sols = _solutions(db, definition_id)
    group_solutions(sols, threshold)
    db.commit()
    groups: dict[int, list[Solution]] = {}
    for s in sols:
        groups.setdefault(s.group_id, []).append(s)
    return [SolutionGroup(group_id=g, solutions=ss) for g, ss in groups.items()]
