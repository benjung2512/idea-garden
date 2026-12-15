from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

from app.deps import AppState
from app.models import Cluster, ProblemCard, QuestionLog, User


def get_state(request: Request) -> AppState:
    return request.app.state.app_state


def own_card(db: Session, user: User, card_id: int) -> ProblemCard:
    card = db.get(ProblemCard, card_id)
    if card is None or card.user_id != user.id:
        raise HTTPException(404, "카드를 찾을 수 없어요")
    return card


def own_cluster(db: Session, user: User, cluster_id: int) -> Cluster:
    c = db.get(Cluster, cluster_id)
    if c is None or c.user_id != user.id:
        raise HTTPException(404, "묶음을 찾을 수 없어요")
    return c


def own_question(db: Session, user: User, qid: int) -> QuestionLog:
    q = db.get(QuestionLog, qid)
    if q is None or q.user_id != user.id:
        raise HTTPException(404, "질문을 찾을 수 없어요")
    return q


def safe_embed(state: AppState, text: str) -> list[float] | None:
    """임베딩 실패가 기록 저장을 막지 않도록 한다."""
    try:
        return state.embedder.embed([text])[0]
    except Exception:  # noqa: BLE001
        return None
