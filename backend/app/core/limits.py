"""사용자별 하루 AI 질문 한도 (한국 시간 자정 기준)."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import and_, func, not_, select
from sqlalchemy.orm import Session

from app.models import QuestionLog

KST = ZoneInfo("Asia/Seoul")


def kst_day_start_utc(now: datetime | None = None) -> datetime:
    now = (now or datetime.now(timezone.utc)).astimezone(KST)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return start.astimezone(timezone.utc)


def questions_today(db: Session, user_id: int) -> int:
    return db.scalar(
        select(func.count(QuestionLog.id)).where(
            QuestionLog.user_id == user_id,
            QuestionLog.created_at >= kst_day_start_utc(),
            QuestionLog.question_text != "",  # 판별·평가·초안 같은 구조화 로그는 질문이 아님
            # '생각 넓히기' 10개는 한 번의 호출로 만들므로 토큰이 기록된 첫 행 하나만 센다
            not_(and_(QuestionLog.question_type == "widen", QuestionLog.tokens_in == 0)),
        )
    ) or 0


def check_daily_limit(db: Session, user_id: int, limit: int) -> None:
    if questions_today(db, user_id) >= limit:
        raise HTTPException(
            status_code=429,
            detail={"code": "daily_limit", "message": f"오늘 받을 수 있는 질문 {limit}개를 모두 썼어요. 내일 다시 만나요."},
        )

