"""메인 기록 + Discover 발산.

1. 메인: 불편함·아이디어를 자유롭게 기록한다 (POST /ideas). AI 질문 없음.
2. 그중 하나를 골라 키우기 시작 (POST /ideas/{id}/grow) → 더블 다이아몬드의 주제가 된다.
3. Discover: 그 주제 안에서 문제 인식을 발산한다 (POST /ideas/{id}/cards).
   카드마다 구체 질문(concrete) / 해결책형이면 되돌리기 질문(revert).
"""
import random
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.common import get_state, growing_idea, own_card, own_idea, own_question, safe_embed
from app.core.db import get_db
from app.core.limits import check_daily_limit
from app.core.security import current_user
from app.deps import AppState
from app.models import Cluster, ClusterMember, Idea, Meeting, MeetingItem, MindmapNode, ProblemCard, ProblemDefinition, QuestionLog, User
from app.services import new_area, rewards
from app.schemas import CardOut, DiscoverAskIn, IdeaIn, IdeaOut, IdeaPatch, MemoIn, ProblemCardIn, QuestionOut, RevertIn
from app.services.mindmap.keywords import hide_private
from app.services.questions import ask, ask_unstick, classify_solution_form

router = APIRouter(tags=["discover"])


def idea_out(db: Session, idea: Idea) -> IdeaOut:
    def count(q):
        return db.scalar(q) or 0

    cluster_ids = select(Cluster.id).where(Cluster.idea_id == idea.id)
    origin = db.get(Idea, idea.origin_idea_id) if idea.origin_idea_id else None
    map_id = db.scalar(
        select(MindmapNode.mindmap_id).where(MindmapNode.idea_id == idea.id, MindmapNode.parent_id.is_(None)).order_by(MindmapNode.id).limit(1)
    )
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
        origin_idea_id=idea.origin_idea_id,
        origin_stage=idea.origin_stage,
        origin_text=origin.raw_text if origin else None,
        map_id=map_id,
        map_branches=count(select(func.count(MindmapNode.id)).where(MindmapNode.mindmap_id == map_id)) - 1 if map_id else 0,
        quick=idea.quick is not None,
        from_item=db.scalar(
            select(MeetingItem.id).where(
                MeetingItem.idea_id == idea.id, MeetingItem.status == "growing", MeetingItem.route["way"].as_string() == "problem",
            ).limit(1)
        ) if idea.from_meeting else None,
        created_at=idea.created_at,
    )


@router.post("/ideas", response_model=IdeaOut)
def create_idea(
    body: IdeaIn,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    """메인 기록: 원문 그대로 저장만 한다. 정리는 키우기를 시작한 뒤에.

    다른 주제를 키우다 "방금 떠오른 아이디어"로 적은 것이면 origin_idea_id·origin_stage로 출처를 남긴다.
    """
    if body.origin_idea_id is not None:
        own_idea(db, user, body.origin_idea_id)
    idea = Idea(
        user_id=user.id,
        raw_text=body.raw_text.strip(),
        input_type=body.input_type,
        origin_idea_id=body.origin_idea_id,
        origin_stage=body.origin_stage if body.origin_idea_id is not None else None,
    )
    db.add(idea)
    db.flush()
    rewards.grant_for_idea(db, state.settings, user.id, idea.id)  # 기록하면 리워드 (하루 상한)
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
        idea.quick = {}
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
    lens = body.lens
    if body.question_log_id is not None:
        q = db.get(QuestionLog, body.question_log_id)
        if q is None or q.user_id != user.id or q.target_type != "idea" or q.target_id != idea.id:
            raise HTTPException(400, "이 주제의 질문이 아니에요")
        lens = lens or (q.raw_output or {}).get("lens")
    card = ProblemCard(idea_id=idea.id, user_id=user.id, text=text, lens=lens, embedding=safe_embed(state, text))
    db.add(card)
    db.flush()
    got = new_area.grant_for_card(db, state.settings, card)  # 평소와 다른 영역이면 리워드 (하루 상한)
    db.commit()
    return CardOut.model_validate(card).model_copy(update={"new_area_reward": got})


@router.post("/ideas/{idea_id}/memos", response_model=CardOut)
def add_memo(
    idea_id: int,
    body: MemoIn,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    """생각 메모: 어느 단계에서든 질문과 상관없이 이 주제에 떠오른 생각을 남긴다.

    발견 카드와 같은 곳에 쌓여(source=memo) 정의에서 다른 카드와 함께 묶을 수 있다.
    """
    idea = growing_idea(db, user, idea_id)
    card = ProblemCard(
        idea_id=idea.id,
        user_id=user.id,
        text=body.text,
        stage=body.stage,
        source="memo",
        embedding=safe_embed(state, body.text),
    )
    db.add(card)
    db.commit()
    return card


# ---------------- Discover 갈래 질문 (주제 단위) ----------------
# 더블 다이아몬드 Discover의 실제 리서치 활동을 다섯 갈래로 나눠 돌아가며 묻는다.
LENSES: dict[str, tuple[str, str]] = {
    "assumption": ("가정 꺼내기", "사용자가 이 주제에서 당연하다고 믿고 있는 것과 그 근거를 꺼내게 한다"),
    "who": ("누가 겪나", "나 말고 이 불편함을 겪거나 얽혀 있는 사람·기관(이해관계자)을 넓혀 보게 한다"),
    "context": ("언제·어디서", "하루 흐름 속에서 불편함이 시작되고 심해지는 장면과 그 앞뒤를 따라가게 한다"),
    "workaround": ("지금은 어떻게 버티나", "지금의 우회 방법, 드는 시간·돈, 써 본 기존 서비스와 그 아쉬움을 보게 한다"),
    "verify": ("직접 확인할 일", "누구에게 물어보고 어디서 무엇을 관찰해 짐작을 확인할지 리서치 계획을 세우게 한다"),
}
RECENT_CARDS = 8
RECENT_QA = 6


def _discover_logs(db: Session, idea_id: int) -> list[QuestionLog]:
    return db.scalars(
        select(QuestionLog)
        .where(
            QuestionLog.question_type == "discover",
            QuestionLog.target_type == "idea",
            QuestionLog.target_id == idea_id,
        )
        .order_by(QuestionLog.id)
    ).all()


def _lens_of(q: QuestionLog) -> str | None:
    return (q.raw_output or {}).get("lens")


def meeting_words(db: Session, idea: Idea) -> str:
    """회의 안건에서 온 주제면 그 회의에서 나온 말. 안건 글은 짧아서 이것이 없으면 어디에나 맞는 질문이 나온다."""
    row = db.execute(
        select(Meeting, MeetingItem).join(MeetingItem, MeetingItem.meeting_id == Meeting.id)
        .where(MeetingItem.idea_id == idea.id, Meeting.user_id == idea.user_id).order_by(MeetingItem.id.desc()).limit(1)
    ).first() if idea.from_meeting else None
    if row is None:
        return ""
    m, item = row
    others = [f"- {i.text}" for i in m.items if i.id != item.id and i.kind in ("decided", "open") and i.status != "dropped"][:6]
    return hide_private("\n".join(filter(None, [
        f"회의 이름: {m.title}", item.quote and f"이 안건에서 나온 말:\n{item.quote}", (item.route or {}).get("why") and f"못 정한 까닭: {item.route['why']}",
        others and "같은 회의의 다른 안건:\n" + "\n".join(others),
    ])))


@router.get("/ideas/{idea_id}/discover", response_model=list[QuestionOut])
def discover_questions(idea_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    idea = own_idea(db, user, idea_id)
    return _discover_logs(db, idea.id)


@router.post("/questions/{question_id}/unstick", response_model=QuestionOut)
async def unstick(
    question_id: int, db: Session = Depends(get_db), user: User = Depends(current_user), state: AppState = Depends(get_state),
):
    """Discover 질문에서 막혔다. 최근 장면 → 반대로 뒤집기를 번갈아, 막힌 질문을 더 쉽게 바꿔 준다."""
    q = own_question(db, user, question_id)
    if q.question_type != "discover":
        raise HTTPException(400, "문제 찾기 질문에서만 쓸 수 있어요")
    idea = growing_idea(db, user, q.target_id)
    check_daily_limit(db, user.id, state.settings.daily_ai_question_limit)
    cards = db.scalars(
        select(ProblemCard.text).where(ProblemCard.idea_id == idea.id).order_by(ProblemCard.id.desc()).limit(RECENT_CARDS)
    ).all()
    notes = "\n".join(filter(None, [meeting_words(db, idea), *(f"- {t}" for t in cards)]))
    log = await ask_unstick(db, state, user, "idea", idea.id, idea.raw_text, notes, q.question_text, ("scene", "flip"))
    log.raw_output = {**(log.raw_output or {}), "lens": _lens_of(q)}  # 답으로 만든 카드가 같은 갈래로 세어지게
    db.commit()
    db.refresh(log)
    return log


@router.post("/ideas/{idea_id}/discover", response_model=QuestionOut)
async def discover_ask(
    idea_id: int,
    body: DiscoverAskIn | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    """주제 단위 Discover 질문 하나. 갈래를 비우면 가장 덜 물어본 갈래(같으면 순서대로)."""
    idea = growing_idea(db, user, idea_id)
    check_daily_limit(db, user.id, state.settings.daily_ai_question_limit)
    logs = _discover_logs(db, idea.id)
    lens = body.lens if body and body.lens else None
    if lens is None:
        counts = {k: sum(1 for q in logs if _lens_of(q) == k) for k in LENSES}
        lens = min(LENSES, key=lambda k: counts[k])  # dict 순서 = 갈래 순서
    name, goal = LENSES[lens]

    cards = db.scalars(
        select(ProblemCard.text).where(ProblemCard.idea_id == idea.id).order_by(ProblemCard.id.desc()).limit(RECENT_CARDS)
    ).all()
    answered = [q for q in logs if q.answer_text][-RECENT_QA:]
    qa = "\n".join(f"- Q: {q.question_text}\n  A: {q.answer_text}" for q in answered) or "(아직 없음)"
    same_lens = [q.question_text for q in logs if _lens_of(q) == lens]
    spec = state.prompts.get("discover")
    pool = spec.fixed_map.get(lens) or []
    openers = (idea.from_meeting and spec.openers.get(f"{lens}_meeting")) or spec.openers.get(lens) or []
    if openers and not same_lens:  # AI가 안 될 때 첫 질문은 가벼운 후보 중에서
        pool = [random.choice(openers)]
    told = meeting_words(db, idea)

    asked = await ask(
        db,
        state,
        user,
        question_type="discover",
        target_type="idea",
        target_id=idea.id,
        variables={
            "topic": idea.raw_text,
            "lens_name": name,
            "lens_goal": goal,
            "cards": "\n".join(f"- {t}" for t in cards) or "(아직 없음)",
            "qa": qa,
            "meeting": told or "(없음)",
        },
        context_summary=f"[{lens}] {idea.raw_text}",
        previous_questions=[q.question_text for q in logs],
        fixed_index=len(same_lens),
        fixed_pool=list(pool) if isinstance(pool, list) else [pool],
        about="\n".join([idea.raw_text, *cards, told]),
    )
    asked.log.raw_output = {**(asked.log.raw_output or {}), "lens": lens}
    db.commit()
    db.refresh(asked.log)
    return asked.log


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
