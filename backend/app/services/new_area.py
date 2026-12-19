"""새로운 영역 리워드: 평소 내 생각과 먼 쪽의 문제 인식을 적으면 리워드를 준다.

판단은 '나 자신과 비교'로만 한다. 임베딩 유사도의 절대값은 모델마다 범위가 달라서
(e5는 0.85~0.88에 몰리고, Gemini 임베딩은 또 다르다) 기준선으로 쓰지 않는다.

1. 새 카드와 가장 가까운 내 지난 카드의 유사도(nn)를 잰다.
2. 지난 카드들도 각자 '그보다 먼저 적은 카드 중 가장 가까운 것'과의 유사도를 잰다 → 내 평소 분포.
3. 새 카드의 nn이 그 분포의 하위 top_percent% 안이면(= 평소보다 멀리 갔으면) 새로운 영역.
4. 엉뚱한 글 막기: 최소 글자 수, 하루 적립 한도, 그리고 그 주제(키우는 기록의 첫 카드)와의
   유사도가 내 평소 '카드-주제' 유사도 분포의 하위 topic_floor_percent% 보다 낮으면 제외.
5. 지난 카드가 min_history장보다 적으면 비교할 평소가 없으니 판단하지 않는다.

좋은 생각·나쁜 생각을 가리는 점수가 아니다. 화면에도 점수는 보여 주지 않는다.
"""
from datetime import datetime, timedelta, timezone

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import ProblemCard, RewardLog

REASON = "new_area"


def _unit(rows: list[list[float]]) -> np.ndarray:
    m = np.asarray(rows, dtype=float)
    n = np.linalg.norm(m, axis=1, keepdims=True)
    n[n == 0] = 1.0
    return m / n


def _granted_today(db: Session, user_id: int) -> int:
    start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    return int(
        db.scalar(
            select(func.count()).where(
                RewardLog.user_id == user_id, RewardLog.reason == REASON, RewardLog.created_at >= start,
                RewardLog.created_at < start + timedelta(days=1),
            )
        )
        or 0
    )


def is_new_area(db: Session, settings: Settings, card: ProblemCard) -> bool:
    """이 카드가 평소 내 생각과 다른 영역인지. 적립은 하지 않는다."""
    if card.embedding is None or len((card.text or "").strip()) < settings.new_area_min_chars:
        return False
    past = db.scalars(
        select(ProblemCard)
        .where(ProblemCard.user_id == card.user_id, ProblemCard.id != card.id, ProblemCard.embedding.is_not(None))
        .order_by(ProblemCard.id.desc())
        .limit(settings.new_area_history_window)
    ).all()[::-1]  # 오래된 것부터
    if len(past) < settings.new_area_min_history:
        return False

    vecs = _unit([list(c.embedding) for c in past])
    me = _unit([list(card.embedding)])[0]

    # 1·2. 평소 분포: 각 카드가 그보다 먼저 적은 카드와 얼마나 가까웠나
    sims = vecs @ vecs.T
    baseline = [float(sims[i, :i].max()) for i in range(1, len(past))]
    nn = float((vecs @ me).max())
    if nn > float(np.percentile(baseline, settings.new_area_top_percent)):
        return False

    # 4. 주제와 아예 무관한 글은 제외: 주제 = 그 기록의 첫 카드(키우기 시작할 때의 기록 문장)
    seed_of: dict[int, int] = {}
    for i, c in enumerate(past):
        seed_of.setdefault(c.idea_id, i)
    topic_base = [float(sims[i, seed_of[c.idea_id]]) for i, c in enumerate(past) if seed_of[c.idea_id] != i]
    if card.idea_id not in seed_of:
        return False  # 주제의 첫 카드가 없으면 무관한지 알 수 없다
    my_topic = float(vecs[seed_of[card.idea_id]] @ me)
    if len(topic_base) >= settings.new_area_min_history // 2 and my_topic < float(
        np.percentile(topic_base, settings.new_area_topic_floor_percent)
    ):
        return False
    return True


def grant_for_card(db: Session, settings: Settings, card: ProblemCard) -> int:
    """새로운 영역이면 적립하고 적립한 양을, 아니면 0을 돌려준다. 커밋은 호출한 쪽에서."""
    if settings.reward_new_area <= 0 or _granted_today(db, card.user_id) >= settings.new_area_daily_max:
        return 0
    if not is_new_area(db, settings, card):
        return 0
    db.add(RewardLog(user_id=card.user_id, delta=settings.reward_new_area, reason=REASON, ref_id=card.id))
    return settings.reward_new_area
