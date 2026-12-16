"""정보 피드 v0 (목업). Develop에서 막혔을 때 내 문제와 본질이 비슷한 사례 3개를 보여 준다."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.common import get_state
from app.api.develop import own_definition
from app.core.db import get_db
from app.core.security import current_user
from app.deps import AppState
from app.models import FeedItem, FeedReaction, User
from app.schemas import FeedItemOut, FeedMatch, FeedReactionIn
from app.services.feed import match

router = APIRouter(tags=["feed"])


@router.get("/feed", response_model=list[FeedItemOut])
def browse(tag: str | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)):
    items = db.scalars(select(FeedItem).order_by(FeedItem.id)).all()
    if tag:
        items = [i for i in items if tag in (i.tags or [])]
    return items


@router.get("/definitions/{definition_id}/feed", response_model=list[FeedMatch])
def for_definition(
    definition_id: int,
    k: int = 3,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    """문제 정의(누구·필요·인사이트)를 임베딩해 사례의 불편함 문장과 비교한다. 보여 준 기록(shown)을 남긴다."""
    d = own_definition(db, user, definition_id)
    query = f"{d.who} {d.need}. {d.insight}"
    vec = state.embedder.embed([query])[0]
    found = match(db, vec, max(1, min(k, 10)))
    for item, sim in found:
        db.add(
            FeedReaction(
                user_id=user.id, feed_item_id=item.id, context_type="definition",
                context_id=d.id, action="shown", similarity=round(sim, 4),
            )
        )
    db.commit()
    return [FeedMatch(item=i, similarity=round(s, 4)) for i, s in found]


@router.post("/feed/{item_id}/reaction", status_code=204)
def react(
    item_id: int, body: FeedReactionIn, db: Session = Depends(get_db), user: User = Depends(current_user)
):
    if db.get(FeedItem, item_id) is None:
        raise HTTPException(404, "사례를 찾을 수 없어요")
    if body.context_type == "definition" and body.context_id:
        own_definition(db, user, body.context_id)
    db.add(
        FeedReaction(
            user_id=user.id, feed_item_id=item_id, context_type=body.context_type,
            context_id=body.context_id, action=body.action,
        )
    )
    db.commit()
