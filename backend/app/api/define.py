"""Define: 사용자가 직접 묶기(AI는 요청할 때만 힌트) + 묶음별 5Whys."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.common import get_state, growing_idea, own_card, own_cluster, own_idea
from app.core.db import get_db
from app.core.limits import check_daily_limit
from app.core.security import current_user
from app.deps import AppState
from app.ml.embedder import centroid, cosine
from app.models import Cluster, ClusterMember, Evaluation, ProblemCard, ProblemDefinition, QuestionLog, User
from app.schemas import (
    ClusterIn,
    ClusterOut,
    ClusterPatch,
    FiveWhysOut,
    HintOut,
    MemberIn,
    WhysCheckIn,
    WhysCheckOut,
    WhysSignalOut,
)
from app.services.questions import ask
from app.services.whys_signal import detect

router = APIRouter(prefix="/clusters", tags=["define"])
# 묶음은 키우는 기록(주제) 하나에 속한다: /ideas/{id}/clusters
idea_router = APIRouter(prefix="/ideas/{idea_id}/clusters", tags=["define"])

MAX_WHYS = 5
SUMMARY_CARDS = 8  # 범용 AI에 보낼 대표 카드 수


def to_out(c: Cluster) -> ClusterOut:
    return ClusterOut(
        id=c.id,
        idea_id=c.idea_id,
        name=c.name,
        statement=c.statement,
        card_ids=[m.problem_card_id for m in c.members],
        created_at=c.created_at,
    )


def member_cards(c: Cluster) -> list[ProblemCard]:
    return [m.card for m in c.members]


def representative_cards(cards: list[ProblemCard], k: int = SUMMARY_CARDS) -> list[ProblemCard]:
    """경량 요약: 묶음 중심에 가까운 카드 k개 (핵심 문장 위주)."""
    with_vec = [c for c in cards if c.embedding]
    if len(cards) <= k or not with_vec:
        return cards[:k]
    center = centroid([c.embedding for c in with_vec])
    return sorted(with_vec, key=lambda c: -cosine(c.embedding, center))[:k]


@idea_router.get("", response_model=list[ClusterOut])
def list_clusters(idea_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    idea = own_idea(db, user, idea_id)
    cs = db.scalars(select(Cluster).where(Cluster.idea_id == idea.id).order_by(Cluster.id)).all()
    return [to_out(c) for c in cs]


@idea_router.post("", response_model=ClusterOut)
def create_cluster(idea_id: int, body: ClusterIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    idea = growing_idea(db, user, idea_id)
    c = Cluster(user_id=user.id, idea_id=idea.id, name=body.name.strip(), statement=body.statement)
    db.add(c)
    db.commit()
    return to_out(c)


@router.patch("/{cluster_id}", response_model=ClusterOut)
def update_cluster(
    cluster_id: int, body: ClusterPatch, db: Session = Depends(get_db), user: User = Depends(current_user)
):
    c = own_cluster(db, user, cluster_id)
    if body.name is not None:
        c.name = body.name.strip()
    if body.statement is not None:
        c.statement = body.statement.strip()
    db.commit()
    return to_out(c)


@router.delete("/{cluster_id}", status_code=204)
def delete_cluster(cluster_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c = own_cluster(db, user, cluster_id)
    if db.scalar(select(ProblemDefinition.id).where(ProblemDefinition.cluster_id == c.id).limit(1)):
        raise HTTPException(400, "문제 정의까지 만든 묶음은 지울 수 없어요")
    for e in db.scalars(select(Evaluation).where(Evaluation.cluster_id == c.id)):
        db.delete(e)
    db.delete(c)  # 질문 로그는 남긴다
    db.commit()


@router.post("/{cluster_id}/members", response_model=ClusterOut)
def add_member(
    cluster_id: int, body: MemberIn, db: Session = Depends(get_db), user: User = Depends(current_user)
):
    c = own_cluster(db, user, cluster_id)
    card = own_card(db, user, body.card_id)
    if card.idea_id != c.idea_id:
        raise HTTPException(400, "같은 주제에서 발산한 카드만 묶을 수 있어요")
    if not any(m.problem_card_id == card.id for m in c.members):
        c.members.append(ClusterMember(problem_card_id=card.id, added_by=body.added_by))
        if card.source != "memo":  # 메모의 stage는 적은 단계라 그대로 둔다
            card.stage = "define"
    db.commit()
    db.refresh(c)
    return to_out(c)


@router.delete("/{cluster_id}/members/{card_id}", response_model=ClusterOut)
def remove_member(
    cluster_id: int, card_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)
):
    c = own_cluster(db, user, cluster_id)
    c.members = [m for m in c.members if m.problem_card_id != card_id]
    db.commit()
    db.refresh(c)
    return to_out(c)


@router.get("/{cluster_id}/hints", response_model=list[HintOut])
def hints(
    cluster_id: int,
    k: int = 3,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    """묶음 힌트 (light): 묶음에 아직 없는 카드 중 묶음과 가장 가까운 k개. 요청할 때만 보여 준다.

    묶음이 비어 있으면 묶음 한 문장(없으면 이름)을 임베딩해 기준으로 쓴다.
    베타 규모에서는 사용자 카드 수가 적어 파이썬에서 계산한다. 커지면 pgvector <=> 로 옮긴다.
    """
    c = own_cluster(db, user, cluster_id)
    members = member_cards(c)
    vecs = [m.embedding for m in members if m.embedding]
    if vecs:
        center = centroid(vecs)
    else:
        center = state.embedder.embed([c.statement or c.name])[0]
    in_cluster = {m.id for m in members}
    candidates = db.scalars(
        select(ProblemCard).where(
            ProblemCard.user_id == user.id,
            ProblemCard.idea_id == c.idea_id,
            ProblemCard.embedding.is_not(None),
        )
    ).all()
    scored = [
        HintOut(card=card, similarity=round(cosine(card.embedding, center), 4))
        for card in candidates
        if card.id not in in_cluster
    ]
    scored.sort(key=lambda h: -h.similarity)
    return scored[: max(1, min(k, 10))]


# ---------------- 5Whys ----------------


def _whys_logs(db: Session, cluster_id: int) -> list[QuestionLog]:
    return list(
        db.scalars(
            select(QuestionLog)
            .where(
                QuestionLog.target_type == "cluster",
                QuestionLog.target_id == cluster_id,
                QuestionLog.question_type == "5whys",
            )
            .order_by(QuestionLog.id)
        ).all()
    )


def _pending(logs: list[QuestionLog]) -> QuestionLog | None:
    last = logs[-1] if logs else None
    if last and last.answer_text is None and last.feedback != "skip":
        return last
    return None


def _state(logs: list[QuestionLog], current: QuestionLog | None) -> FiveWhysOut:
    answered = [q for q in logs if q.answer_text]
    return FiveWhysOut(
        done=len(answered) >= MAX_WHYS,
        depth=len(answered),
        question=current,
        history=logs,
    )


@router.get("/{cluster_id}/fivewhys", response_model=FiveWhysOut)
def fivewhys_state(cluster_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    own_cluster(db, user, cluster_id)
    logs = _whys_logs(db, cluster_id)
    return _state(logs, _pending(logs))


@router.post("/{cluster_id}/fivewhys/check", response_model=WhysCheckOut)
def fivewhys_check(
    cluster_id: int,
    body: WhysCheckIn,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    """답을 저장하기 전에 살핀다 (경량: 규칙 + 임베딩, AI 질문 한도에 세지 않음).

    막힌 답이면 화면이 "여기서 멈출까요, 다른 쪽에서 볼까요?"를, 본성·사회 구조 수준의 답이면
    바로 윗단계 답을 원인 후보로 보여 준다. 무엇을 할지는 사용자가 고른다.
    """
    c = own_cluster(db, user, cluster_id)
    answered = [q.answer_text for q in _whys_logs(db, cluster_id) if q.answer_text]
    sig = detect(body.answer_text, answered, state.embedder, state.settings, statement=c.statement)
    return WhysCheckOut(signal=WhysSignalOut(**sig.__dict__) if sig else None)


@router.post("/{cluster_id}/fivewhys/next", response_model=FiveWhysOut)
async def fivewhys_next(
    cluster_id: int,
    angle: Literal["same", "other"] = "same",
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    """다음 "왜" 질문. 답하지 않은 질문이 있으면 그 질문을 그대로 돌려준다.

    angle=other: 사용자가 "다른 쪽에서 보기"를 골랐다. 답하지 않은 질문은 건너뛰고(feedback=skip)
    같은 깊이에서 시선을 옮긴 질문을 새로 묻는다.
    """
    c = own_cluster(db, user, cluster_id)
    logs = _whys_logs(db, cluster_id)
    pending = _pending(logs)
    if pending and angle == "other":
        pending.feedback = "skip"
        db.commit()
        pending = None
    if pending:
        return _state(logs, pending)
    answered = [q for q in logs if q.answer_text]
    if len(answered) >= MAX_WHYS:
        return _state(logs, None)
    cards = member_cards(c)
    if not cards:
        raise HTTPException(400, "묶음에 카드를 하나 이상 넣어 주세요")
    if not (c.statement or "").strip():
        raise HTTPException(400, "묶음을 한 문장으로 먼저 적어 주세요")
    check_daily_limit(db, user.id, state.settings.daily_ai_question_limit)

    reps = representative_cards(cards)
    cards_text = "\n".join(f"- {card.text}" for card in reps)
    history = "\n".join(
        f"{i}. 질문: {q.question_text}\n   답: {q.answer_text}" for i, q in enumerate(answered, 1)
    ) or "(없음)"
    depth = len(answered) + 1
    summary = f"[묶음] {c.name}: {c.statement}\n[카드]\n{cards_text}\n[이전 문답]\n{history}"

    asked = await ask(
        db,
        state,
        user,
        question_type="5whys",
        target_type="cluster",
        target_id=c.id,
        variables={
            "cluster_name": c.name,
            "statement": c.statement,
            "cards": cards_text,
            "history": history,
            "depth": depth,
            "angle_note": '[다른 쪽에서 보기] 바로 앞 질문에서 막혔다. 같은 깊이에서 시선을 옮겨 묻는다.'
            if angle == "other"
            else "",
        },
        context_summary=summary + ("\n[다른 쪽에서 보기]" if angle == "other" else ""),
        previous_questions=[q.question_text for q in logs],
        fixed_index=None if angle == "other" else len(answered),
        fixed_pool=list(state.prompts.get("5whys").fixed_map.get("other_angle") or []) if angle == "other" else None,
    )
    logs.append(asked.log)
    return _state(logs, asked.log)
