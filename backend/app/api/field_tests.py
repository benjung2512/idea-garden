"""Deliver의 가장 작은 테스트.

더블 다이아몬드의 Deliver는 '완성해서 내놓기'가 아니라 작게 시험해 보고, 안 되는 건 버리고 되는 건 다듬는 단계다.
1) 테스트 계획: 가설 · 누구에게 몇 명(audience, 보여 줄 사람 없이 혼자 확인하면 SOLO_AUDIENCE) · 할 일(시제품: 앱 없이 사람이 흉내 내도 됨)
   · 성공 기준(미리 숫자로) · 실패하면 돌아갈 단계(선택지)
2) 며칠 뒤(due_at) 앱이 "테스트 해 보셨어요?"라고 다시 묻는다
   → 결과(숫자) · 기준 달성(met) · 기억에 남는 반응(quote) · 배운 것 · 유지/수정/버리기
AI는 쓰지 않는다. 모든 칸은 사용자가 쓴다.
"""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.develop import own_solution
from app.core.db import get_db
from app.core.security import current_user
from app.models import Cluster, Idea, ProblemDefinition, Solution, SolutionTest, User
from app.schemas import DueTestOut, TestIn, TestOut, TestPatch

# 보여 줄 사람 없이 혼자 찾아보며 확인하는 테스트는 audience에 이 말을 저장한다 (frontend Grow.tsx SOLO와 같은 값)
SOLO_AUDIENCE = "혼자 확인"

router = APIRouter(tags=["deliver-tests"])


def own_test(db: Session, user: User, test_id: int) -> SolutionTest:
    t = db.get(SolutionTest, test_id)
    if t is None or t.user_id != user.id:
        raise HTTPException(404, "테스트를 찾을 수 없어요")
    return t


@router.get("/solutions/{solution_id}/tests", response_model=list[TestOut])
def list_tests(solution_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    s = own_solution(db, user, solution_id)
    return db.scalars(select(SolutionTest).where(SolutionTest.solution_id == s.id).order_by(SolutionTest.id)).all()


@router.post("/solutions/{solution_id}/tests", response_model=TestOut)
def add_test(solution_id: int, body: TestIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    s = own_solution(db, user, solution_id)
    t = SolutionTest(
        solution_id=s.id,
        user_id=user.id,
        hypothesis=body.hypothesis.strip(),
        action=body.action.strip(),
        audience=(body.audience or "").strip() or None,
        success_criterion=body.success_criterion.strip(),
        on_fail=body.on_fail,
        due_at=datetime.now(timezone.utc) + timedelta(days=body.check_after_days),
    )
    db.add(t)
    db.commit()
    return t


@router.patch("/tests/{test_id}", response_model=TestOut)
def edit_test(test_id: int, body: TestPatch, db: Session = Depends(get_db), user: User = Depends(current_user)):
    t = own_test(db, user, test_id)
    optional = ("result", "learned", "quote", "audience")
    for k in ("hypothesis", "action", "success_criterion", *optional):
        v = getattr(body, k)
        if v is not None:
            setattr(t, k, (v.strip() or None) if k in optional else v.strip())
    if body.met is not None:
        t.met = body.met
    if body.on_fail is not None:
        t.on_fail = body.on_fail
    if body.decision is not None:
        if not (t.result or "").strip():
            raise HTTPException(400, "결과를 먼저 적어 주세요")
        t.decision = body.decision
        t.decided_at = datetime.now(timezone.utc)
    db.commit()
    return t


@router.get("/tests/due", response_model=list[DueTestOut])
def due_tests(db: Session = Depends(get_db), user: User = Depends(current_user)):
    """결과를 물어볼 날이 지났는데 아직 판단(유지/수정/버리기)이 없는 테스트."""
    now = datetime.now(timezone.utc)
    rows = db.execute(
        select(SolutionTest, Solution, ProblemDefinition, Idea)
        .join(Solution, Solution.id == SolutionTest.solution_id)
        .join(ProblemDefinition, ProblemDefinition.id == Solution.definition_id)
        .join(Cluster, Cluster.id == ProblemDefinition.cluster_id)
        .outerjoin(Idea, Idea.id == Cluster.idea_id)
        .where(SolutionTest.user_id == user.id, SolutionTest.decision.is_(None))
        .order_by(SolutionTest.due_at)
    ).all()
    out = []
    for t, s, d, idea in rows:
        due = t.due_at if t.due_at.tzinfo else t.due_at.replace(tzinfo=timezone.utc)  # sqlite는 tz를 잃는다
        if due <= now:
            out.append(
                DueTestOut(
                    test=t,
                    solution_text=s.text,
                    definition_id=d.id,
                    idea_id=idea.id if idea else None,
                    idea_text=idea.raw_text if idea else None,
                )
            )
    return out
