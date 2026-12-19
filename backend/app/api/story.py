"""리워드 잔액, 그리고 리워드로만 쓰는 'AI 이야기 정리' (사용자가 쓴 내용으로 300자 이내 글)."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.common import get_state
from app.api.develop import _solutions, own_definition
from app.api.field_tests import SOLO_AUDIENCE
from app.core.db import get_db
from app.core.security import current_user
from app.deps import AppState
from app.models import Cluster, OneLineCard, QuestionLog, SolutionTest, User
from app.services import rewards
from app.services.questions import generate_structured

router = APIRouter(tags=["rewards"])

STORY_MAX = 300


class RewardOut(BaseModel):
    balance: int
    story_cost: int
    per_idea: int
    idea_daily_max: int
    new_area: int
    new_area_daily_max: int


class StoryOut(BaseModel):
    text: str
    balance: int
    log_id: int


@router.get("/rewards", response_model=RewardOut)
def my_rewards(db: Session = Depends(get_db), user: User = Depends(current_user), state: AppState = Depends(get_state)):
    s = state.settings
    return RewardOut(
        balance=rewards.balance(db, user.id),
        story_cost=s.story_reward_cost,
        per_idea=s.reward_per_idea,
        idea_daily_max=s.reward_idea_daily_max,
        new_area=s.reward_new_area,
        new_area_daily_max=s.new_area_daily_max,
    )


def _validate_story(data: dict) -> str | None:
    t = data.get("text")
    if not isinstance(t, str) or not t.strip():
        return "text 없음"
    if len(t.strip()) > STORY_MAX:
        return f"{STORY_MAX}자 넘음"
    return None


@router.post("/definitions/{definition_id}/story", response_model=StoryOut)
async def write_story(
    definition_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    d = own_definition(db, user, definition_id)
    cost = state.settings.story_reward_cost
    have = rewards.balance(db, user.id)
    if have < cost:
        raise HTTPException(402, {"code": "not_enough_reward", "message": f"리워드가 부족해요 (보유 {have} / 필요 {cost})"})

    cl = db.get(Cluster, d.cluster_id)
    whys = db.scalars(
        select(QuestionLog.answer_text).where(
            QuestionLog.question_type == "5whys", QuestionLog.target_id == d.cluster_id, QuestionLog.answer_text.is_not(None)
        ).order_by(QuestionLog.id)
    ).all()
    sols = _solutions(db, d.id)
    tests = db.scalars(
        select(SolutionTest).where(SolutionTest.solution_id.in_([s.id for s in sols] or [0])).order_by(SolutionTest.id)
    ).all()
    card = db.scalar(
        select(OneLineCard).where(OneLineCard.definition_id == d.id).order_by(OneLineCard.version.desc()).limit(1)
    )
    test_lines = []
    for t in tests:
        parts = [f"가설: {t.hypothesis}", f"한 일: {t.action}", f"기준: {t.success_criterion}"]
        if t.audience == SOLO_AUDIENCE:
            parts.insert(1, "방법: 다른 사람에게 보여 주지 않고 혼자 찾아보며 확인")
        elif t.audience:
            parts.insert(1, f"누구에게: {t.audience}")
        for label, v in (("결과", t.result), ("들은 말", t.quote), ("배운 것", t.learned), ("판단", t.decision)):
            if v:
                parts.append(f"{label}: {v}")
        test_lines.append("- " + " / ".join(parts))
    v = {
        "statement": (cl.statement if cl else None) or "(없음)",
        "whys": "\n".join(f"- {w}" for w in whys) or "(없음)",
        "who": d.who,
        "need": d.need,
        "insight": d.insight,
        "hmw": d.hmw_text,
        "solutions": "\n".join(f"- {s.text}" for s in sols) or "(없음)",
        "tests": "\n".join(test_lines) or "(아직 없음)",
        "card": card.sentence if card else "(아직 없음)",
    }
    data, qlog = await generate_structured(
        db, state, user, "story", "definition", d.id, v, f"[이야기 정리] {d.hmw_text}", _validate_story
    )
    if data is None or qlog is None:
        raise HTTPException(503, "지금은 정리할 수 없어요. 리워드는 쓰지 않았어요.")
    rewards.spend(db, user.id, cost, "story", qlog.id)
    db.commit()
    return StoryOut(text=data["text"].strip(), balance=rewards.balance(db, user.id), log_id=qlog.id)
