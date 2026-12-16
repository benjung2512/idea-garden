"""메인 기록 + Discover 발산.

1. 메인: 불편함·아이디어를 자유롭게 기록한다 (POST /ideas). AI 질문 없음.
2. 그중 하나를 골라 키우기 시작 (POST /ideas/{id}/grow) → 더블 다이아몬드의 주제가 된다.
3. Discover: 그 주제 안에서 문제 인식을 발산한다 (POST /ideas/{id}/cards).
   카드마다 구체 질문(concrete) / 해결책형이면 되돌리기 질문(revert).
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.common import get_state, growing_idea, own_card, own_idea, safe_embed
from app.core.db import get_db
from app.core.limits import check_daily_limit
from app.core.security import current_user
from app.deps import AppState
from app.models import Cluster, ClusterMember, Idea, ProblemCard, ProblemDefinition, QuestionLog, User
from app.schemas import CardOut, IdeaIn, IdeaOut, IdeaPatch, ProblemCardIn, QuestionOut, RevertIn
from app.services.questions import ask, classify_solution_form

router = APIRouter(tags=["discover"])


def idea_out(db: Session, idea: Idea) -> IdeaOut:
    def count(q):
        return db.scalar(q) or 0

    cluster_ids = select(Cluster.id).where(Cluster.idea_id == idea.id)
    return IdeaOut(
        id=idea.id,
        raw_text=idea.raw_text,
        growing_since=idea.growing_since,
        card_count=count(select(func.count(ProblemCard.id)).where(ProblemCard.idea_id == idea.id)),
        cluster_count=count(select(func.count(Cluster.id)).where(Cluster.idea_id == idea.id)),
        definition_count=count(
            select(func.count(func.distinct(ProblemDefinition.cluster_id))).where(
                ProblemDefinition.cluster_id.in_(cluster_ids)
            )
        ),
        created_at=idea.created_at,
    )


@router.post("/ideas", response_model=IdeaOut)
def create_idea(body: IdeaIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """메인 기록: 원문 그대로 저장만 한다. 정리는 키우기를 시작한 뒤에."""
    idea = Idea(user_id=user.id, raw_text=body.raw_text.strip(), input_type=body.input_type)
    db.add(idea)
    db.commit()
    return idea_out(db, idea)


@router.get("/ideas", response_model=list[IdeaOut])
def list_ideas(growing: bool | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)):
    q = select(Idea).where(Idea.user_id == user.id)
    if growing is True:
        q = q.where(Idea.growing_since.is_not(None))
    elif growing is False:
        q = q.where(Idea.growing_since.is_(None))
    return [idea_out(db, i) for i in db.scalars(q.order_by(Idea.id.desc())).all()]


@router.get("/ideas/{idea_id}", response_model=IdeaOut)
def get_idea(idea_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return idea_out(db, own_idea(db, user, idea_id))


@router.patch("/ideas/{idea_id}", response_model=IdeaOut)
def edit_idea(idea_id: int, body: IdeaPatch, db: Session = Depends(get_db), user: User = Depends(current_user)):
    idea = own_idea(db, user, idea_id)
    idea.raw_text = body.raw_text.strip()
    db.commit()
    return idea_out(db, idea)


@router.delete("/ideas/{idea_id}", status_code=204)
def delete_idea(idea_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    idea = own_idea(db, user, idea_id)
    if idea.growing_since is not None:
        raise HTTPException(400, "키우기 시작한 기록은 지울 수 없어요")
    db.delete(idea)
    db.commit()


@router.post("/ideas/{idea_id}/grow", response_model=IdeaOut)
def start_growing(
    idea_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    """이 기록으로 더블 다이아몬드를 시작한다. 기록 문장이 Discover의 첫 카드가 된다. 두 번 불러도 같다."""
    idea = own_idea(db, user, idea_id)
    if idea.growing_since is None:
        idea.growing_since = datetime.now(timezone.utc)
        text = idea.raw_text.strip()
        db.add(ProblemCard(idea_id=idea.id, user_id=user.id, text=text, embedding=safe_embed(state, text)))
        db.commit()
    return idea_out(db, idea)


@router.post("/ideas/{idea_id}/cards", response_model=CardOut)
def add_card(
    idea_id: int,
    body: ProblemCardIn,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    """Discover 발산: 키우는 주제 안에서 문제 인식을 하나 더 적는다."""
    idea = growing_idea(db, user, idea_id)
    text = body.text.strip()
    card = ProblemCard(idea_id=idea.id, user_id=user.id, text=text, embedding=safe_embed(state, text))
    db.add(card)
    db.commit()
    return card


@router.get("/ideas/{idea_id}/cards", response_model=list[CardOut])
def list_cards(idea_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    idea = own_idea(db, user, idea_id)
    return db.scalars(
        select(ProblemCard).where(ProblemCard.idea_id == idea.id).order_by(ProblemCard.id.desc())
    ).all()


@router.patch("/cards/{card_id}", response_model=CardOut)
def edit_card(
    card_id: int,
    body: RevertIn,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    card = own_card(db, user, card_id)
    card.text = body.text.strip()
    card.embedding = safe_embed(state, card.text)
    card.is_solution_form = None  # 문장이 바뀌었으니 다시 판별
    db.commit()
    return card


@router.delete("/cards/{card_id}", status_code=204)
def delete_card(card_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    card = own_card(db, user, card_id)
    for m in db.scalars(select(ClusterMember).where(ClusterMember.problem_card_id == card.id)):
        db.delete(m)
    db.delete(card)  # 원문(ideas)은 남는다
    db.commit()


@router.post("/cards/{card_id}/question", response_model=QuestionOut)
async def card_question(
    card_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    """카드에 대한 다음 질문. 해결책형이면 불편함으로 되돌리는 질문(revert), 아니면 구체 질문(concrete)."""
    check_daily_limit(db, user.id, state.settings.daily_ai_question_limit)
    card = own_card(db, user, card_id)

    if card.is_solution_form is None and card.reverted_from is None:
        card.is_solution_form = await classify_solution_form(db, state, user, card.id, card.text)
        db.commit()

    qtype = "revert" if card.is_solution_form and card.reverted_from is None else "concrete"
    previous = db.scalars(
        select(QuestionLog.question_text).where(
            QuestionLog.target_type == "card",
            QuestionLog.target_id == card.id,
            QuestionLog.question_type == qtype,
        )
    ).all()
    asked = await ask(
        db,
        state,
        user,
        question_type=qtype,
        target_type="card",
        target_id=card.id,
        variables={"card_text": card.text},
        context_summary=card.text,
        previous_questions=list(previous),
        fixed_index=len(previous),
    )
    return asked.log


@router.get("/cards/{card_id}/questions", response_model=list[QuestionOut])
def card_questions(card_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    card = own_card(db, user, card_id)
    return db.scalars(
        select(QuestionLog)
        .where(
            QuestionLog.target_type == "card",
            QuestionLog.target_id == card.id,
            QuestionLog.question_type != "solution_detect",
        )
        .order_by(QuestionLog.id)
    ).all()


@router.post("/cards/{card_id}/revert", response_model=CardOut)
def revert_card(
    card_id: int,
    body: RevertIn,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    """해결책형 카드를 불편함 문장으로 바꾼다. 원래 문장은 reverted_from에 남긴다."""
    card = own_card(db, user, card_id)
    if card.reverted_from is None:
        card.reverted_from = card.text
    card.text = body.text.strip()
    card.is_solution_form = False
    card.embedding = safe_embed(state, card.text)
    db.commit()
    return card
