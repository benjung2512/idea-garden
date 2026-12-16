"""리워드: 잔액은 reward_logs.delta 합. AI 이야기 정리처럼 리워드로만 쓰는 기능에 쓴다."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import RewardLog


def balance(db: Session, user_id: int) -> int:
    return int(db.scalar(select(func.coalesce(func.sum(RewardLog.delta), 0)).where(RewardLog.user_id == user_id)) or 0)


def grant_for_idea(db: Session, settings: Settings, user_id: int, idea_id: int) -> bool:
    """아이디어 기록 적립. 하루(UTC) 상한까지만. 커밋은 호출한 쪽에서."""
    start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    today = db.scalar(
        select(func.count()).where(
            RewardLog.user_id == user_id, RewardLog.reason == "idea", RewardLog.created_at >= start,
            RewardLog.created_at < start + timedelta(days=1),
        )
    )
    if (today or 0) >= settings.reward_idea_daily_max:
        return False
    db.add(RewardLog(user_id=user_id, delta=settings.reward_per_idea, reason="idea", ref_id=idea_id))
    return True


def spend(db: Session, user_id: int, amount: int, reason: str, ref_id: int | None) -> None:
    db.add(RewardLog(user_id=user_id, delta=-amount, reason=reason, ref_id=ref_id))
