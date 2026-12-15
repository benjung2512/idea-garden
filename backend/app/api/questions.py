"""질문에 답하기·평가하기. 답변 길이와 걸린 시간은 '좋은 질문' 판별 재료로 남긴다."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.common import own_question
from app.core.db import get_db
from app.core.security import current_user
from app.models import QuestionLog, User
from app.schemas import AnswerIn, FeedbackIn, QuestionOut

router = APIRouter(prefix="/questions", tags=["questions"])


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def record_answer(q: QuestionLog, answer_text: str) -> None:
    now = datetime.now(timezone.utc)
    text = answer_text.strip()
    q.answer_text = text
    q.answer_length = len(text)
    q.answer_latency_sec = round((now - _aware(q.created_at)).total_seconds(), 1)
    q.answered_at = now


@router.post("/{question_id}/answer", response_model=QuestionOut)
def answer(
    question_id: int, body: AnswerIn, db: Session = Depends(get_db), user: User = Depends(current_user)
):
    q = own_question(db, user, question_id)
    if not q.question_text:
        raise HTTPException(400, "답할 수 있는 질문이 아니에요")
    record_answer(q, body.answer_text)
    db.commit()
    return q


@router.post("/{question_id}/feedback", response_model=QuestionOut)
def feedback(
    question_id: int, body: FeedbackIn, db: Session = Depends(get_db), user: User = Depends(current_user)
):
    q = own_question(db, user, question_id)
    q.feedback = body.feedback
    db.commit()
    return q
