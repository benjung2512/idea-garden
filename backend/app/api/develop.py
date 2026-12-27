"""Develop: 사용자가 해결책을 먼저 직접 쓰고, 막히면 쓴 방향을 잇는 질문이나 SCAMPER 카드를 받는다. 중복 해결책은 임베딩으로 묶는다."""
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
from app.models import ProblemDefinition, QuestionLog, Solution, User
from app.schemas import (
    QuestionOut,
    ScamperIn,
    SolutionGroup,
    SolutionIn,
    SolutionOut,
    SolutionPatch,
)
from app.services.questions import SCAMPER_TYPES, ask, ask_scamper, ask_widen

router = APIRouter(tags=["develop"])

GROUP_THRESHOLD = 0.85  # 이 이상 비슷하면 같은 해결책으로 본다 (e5 기준, 실측 후 조정)


def own_definition(db: Session, user: User, definition_id: int) -> ProblemDefinition:
    d = db.get(ProblemDefinition, definition_id)
    if d is None or d.user_id != user.id:
        raise HTTPException(404, "풀 문제를 찾을 수 없어요")
    return d


def own_solution(db: Session, user: User, solution_id: int) -> Solution:
    s = db.get(Solution, solution_id)
    if s is None or s.user_id != user.id:
        raise HTTPException(404, "해결책을 찾을 수 없어요")
    return s


def definition_text(d: ProblemDefinition) -> str:
    if d.source == "mindmap":  # 정의 단계를 건너뛴 문제: 필요·인사이트 문장이 아니라 마인드맵에서 온 말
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
        if q.question_type not in ("scamper", "widen", "nudge") or q.target_type != "definition" or q.target_id != d.id:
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
    random.shuffle(fresh)
    random.shuffle(rest)
    types = (fresh + rest)[: body.count]
    sols = _solutions(db, d.id)
    sol_text = "\n".join(f"- {s.text}" for s in sols[-10:]) or "(아직 없음)"
    variables = {"definition": definition_text(d), "hmw": d.hmw_text, "solutions": sol_text}
    summary = f"[정의] {variables['definition']}\n[HMW] {d.hmw_text}\n[해결책]\n{sol_text}"
    return await ask_scamper(db, state, user, d.id, types, variables, summary)


@router.post("/definitions/{definition_id}/widen", response_model=list[QuestionOut])
async def widen_questions(
    definition_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    """'생각 넓히기' 질문 10개를 이 문제 정의에 맞게 다시 쓴 것. 정의마다 한 번만 만들고 이후엔 저장된 것을 준다.

    하루 질문 한도는 새로 만들 때만 본다 (10개 묶음을 한 번의 호출로 만들기 때문).
    """
    d = own_definition(db, user, definition_id)
    saved = db.scalars(
        select(QuestionLog)
        .where(
            QuestionLog.question_type == "widen",
            QuestionLog.target_type == "definition",
            QuestionLog.target_id == d.id,
        )
        .order_by(QuestionLog.id)
    ).all()
    if saved:
        return saved
    check_daily_limit(db, user.id, state.settings.daily_ai_question_limit)
    variables = {"definition": definition_text(d), "hmw": d.hmw_text}
    summary = f"[정의] {variables['definition']}\n[HMW] {d.hmw_text}"
    return await ask_widen(db, state, user, d.id, variables, summary)


# ---------------- 막혔을 때 질문 하나 ----------------

FAR_EVERY = 4  # 네 번에 한 번은 완전히 다른 쪽을 묻는다. 나머지는 사용자가 적은 방향을 잇는다


@router.post("/definitions/{definition_id}/nudge", response_model=QuestionOut)
async def nudge(
    definition_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    """해결책을 쓰다 막혔을 때 질문 하나. raw_output.kind = follow(적은 방향 잇기) | far(다른 쪽 보기).

    적은 해결책이 있어야 방향을 이을 수 있다. 하나도 없으면 화면이 '생각 넓히기' 질문(widen)을 쓴다.
    """
    d = own_definition(db, user, definition_id)
    sols = _solutions(db, d.id)
    if not sols:
        raise HTTPException(400, "해결책을 하나 이상 적은 뒤에 받을 수 있어요")
    check_daily_limit(db, user.id, state.settings.daily_ai_question_limit)
    previous = list(
        db.scalars(
            select(QuestionLog.question_text)
            .where(
                QuestionLog.question_type == "nudge",
                QuestionLog.target_type == "definition",
                QuestionLog.target_id == d.id,
            )
            .order_by(QuestionLog.id)
        ).all()
    )
    far = len(previous) % FAR_EVERY == FAR_EVERY - 1
    sol_text = "\n".join(f"- {s.text}" for s in sols[-10:])
    kind = "다른 쪽 보기" if far else "이어 가기"
    variables = {
        "definition": definition_text(d),
        "hmw": d.hmw_text,
        "solutions": sol_text,
        "asked": "\n".join(f"- {q}" for q in previous[-8:]) or "(없음)",
        "kind": kind,
    }
    summary = f"[정의] {variables['definition']}\n[HMW] {d.hmw_text}\n[해결책]\n{sol_text}\n[종류] {kind}"
    asked = await ask(
        db, state, user, "nudge", "definition", d.id, variables, summary,
        previous_questions=previous,
        fixed_pool=list(state.prompts.get("widen").fixed_map.values()) if far else None,
    )
    asked.log.raw_output = {**asked.log.raw_output, "kind": "far" if far else "follow"}
    db.commit()
    return asked.log


# ---------------- 중복 해결책 정리 (light) ----------------


def group_solutions(solutions: list[Solution], threshold: float = GROUP_THRESHOLD) -> None:
    """탐욕적 군집: 앞에서부터 기존 묶음 대표와 충분히 비슷하면 그 묶음에, 아니면 새 묶음.

    group_id = 묶음 대표(가장 먼저 쓴) 해결책 id.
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
