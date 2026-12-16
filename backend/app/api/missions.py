"""Discover 현장 미션: 앱 밖에서 해야 하는 확인 활동(동료에게 묻기·검색하기·직접 관찰하기).

AI는 쓰지 않는다. 문장은 화면의 고정 틀을 사용자가 고쳐 쓰고, 하고 나서 적은 결과는
그 주제의 Discover 카드(lens=verify)가 되어 Define에서 다른 카드와 함께 묶인다.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.common import get_state, growing_idea, own_idea, safe_embed
from app.core.db import get_db
from app.core.security import current_user
from app.deps import AppState
from app.models import Idea, Mission, ProblemCard, QuestionLog, User
from app.schemas import MissionIn, MissionOut, MissionPatch, OpenMissionOut

router = APIRouter(tags=["missions"])


def own_mission(db: Session, user: User, mission_id: int) -> Mission:
    m = db.get(Mission, mission_id)
    if m is None or m.user_id != user.id:
        raise HTTPException(404, "미션을 찾을 수 없어요")
    return m


@router.get("/ideas/{idea_id}/missions", response_model=list[MissionOut])
def list_missions(idea_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    idea = own_idea(db, user, idea_id)
    return db.scalars(select(Mission).where(Mission.idea_id == idea.id).order_by(Mission.id)).all()


@router.post("/ideas/{idea_id}/missions", response_model=MissionOut)
def add_mission(idea_id: int, body: MissionIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    idea = growing_idea(db, user, idea_id)
    if body.question_log_id is not None:
        q = db.get(QuestionLog, body.question_log_id)
        if q is None or q.user_id != user.id:
            raise HTTPException(400, "내 질문이 아니에요")
    m = Mission(
        idea_id=idea.id, user_id=user.id, kind=body.kind, text=body.text.strip(), question_log_id=body.question_log_id
    )
    db.add(m)
    db.commit()
    return m


@router.patch("/missions/{mission_id}", response_model=MissionOut)
def edit_mission(
    mission_id: int,
    body: MissionPatch,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    """결과를 적고 done으로 바꾸면 결과 문장이 그대로 Discover 카드가 된다 (한 번만)."""
    m = own_mission(db, user, mission_id)
    if body.text is not None:
        m.text = body.text.strip()
    if body.result is not None:
        m.result = body.result.strip() or None
    if body.status is not None:
        if body.status == "done" and not (m.result or "").strip():
            raise HTTPException(400, "해 보고 알게 된 것을 먼저 적어 주세요")
        m.status = body.status
        m.done_at = datetime.now(timezone.utc) if body.status == "done" else None
    if m.status == "done" and m.card_id is None and m.result:
        card = ProblemCard(
            idea_id=m.idea_id, user_id=user.id, text=m.result, lens="verify", embedding=safe_embed(state, m.result)
        )
        db.add(card)
        db.flush()
        m.card_id = card.id
    db.commit()
    return m


@router.get("/missions/open", response_model=list[OpenMissionOut])
def open_missions(db: Session = Depends(get_db), user: User = Depends(current_user)):
    """아직 안 한 미션 전부 (메인에서 '해 볼 일'로 보여 준다)."""
    rows = db.execute(
        select(Mission, Idea.raw_text)
        .join(Idea, Idea.id == Mission.idea_id)
        .where(Mission.user_id == user.id, Mission.status == "todo")
        .order_by(Mission.id)
    ).all()
    return [OpenMissionOut(mission=m, idea_text=t) for m, t in rows]
