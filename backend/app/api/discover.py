"""Discover 발산: 아이디어 기록 → 문제 카드 → 구체 질문(concrete) / 되돌리기 질문(revert)."""
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.common import get_state, own_card, safe_embed
from app.core.db import get_db
from app.core.limits import check_daily_limit
from app.core.security import current_user
from app.deps import AppState
from app.models import ClusterMember, Idea, ProblemCard, QuestionLog, User
from app.schemas import CardOut, IdeaIn, QuestionOut, RevertIn
from app.services.questions import ask, classify_solution_form

router = APIRouter(tags=["discover"])


@router.post("/ideas", response_model=CardOut)
def create_idea(
    body: IdeaIn,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    """원문을 그대로 저장하고, 같은 내용으로 문제 카드를 하나 만든다 (임베딩 포함)."""
    idea = Idea(user_id=user.id, raw_text=body.raw_text, input_type=body.input_type)
    db.add(idea)
    db.flush()
    text = body.raw_text.strip()
    card = ProblemCard(
        idea_id=idea.id, user_id=user.id, text=text, embedding=safe_embed(state, text)
    )
    db.add(card)
    db.commit()
    return card


@router.get("/cards", response_model=list[CardOut])
def list_cards(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return db.scalars(
        select(ProblemCard).where(ProblemCard.user_id == user.id).order_by(ProblemCard.id.desc())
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
