"""짧은 길: 단계마다 AI 추천 3개에서 고르거나 직접 적어 결론까지 간다 (services/quick.py).

고른 것은 카드·풀 문제·해결책으로도 남겨서, 언제든 질문에 답하는 긴 길로 이어 갈 수 있다.
회의에서 온 안건이면 결론은 그 회의의 정한 것, 먼저 해 볼 일은 할 일이 된다.
"""
import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api import mindmaps
from app.api.common import get_state, growing_idea, safe_embed
from app.core.db import get_db
from app.core.security import current_user
from app.deps import AppState
from app.models import (
    Cluster,
    ClusterMember,
    Idea,
    Meeting,
    MeetingItem,
    Mission,
    OneLineCard,
    ProblemCard,
    ProblemDefinition,
    Solution,
    Todo,
    User,
)
from app.schemas import QuickOut, QuickPickIn, QuickStep, QuickStepOut
from app.services import quick as service
from app.services.mindmap.keywords import hide_private
from app.services.questions import generate_structured

log = logging.getLogger("quick")
router = APIRouter(tags=["quick"])

NOTES = 10  # AI에 함께 보낼 카드 수
NAMES = {"pain": "힘든 점", "problem": "풀 문제", "solution": "해결책", "next": "먼저 해 볼 일"}


def source_item(db: Session, idea: Idea) -> tuple[Meeting, MeetingItem] | tuple[None, None]:
    """회의에서 온 안건이면 그 회의와 항목."""
    row = db.execute(
        select(Meeting, MeetingItem).join(MeetingItem, MeetingItem.meeting_id == Meeting.id)
        .where(MeetingItem.idea_id == idea.id, Meeting.user_id == idea.user_id).order_by(MeetingItem.id.desc()).limit(1)
    ).first()
    return (row[0], row[1]) if row else (None, None)


def began(db: Session, idea: Idea) -> dict:
    """긴 길로 키우던 주제면 가장 최근에 정한 풀 문제부터 이어 간다."""
    if idea.quick is not None:
        return service.parts(idea.quick)
    d = db.scalar(
        select(ProblemDefinition).join(Cluster, Cluster.id == ProblemDefinition.cluster_id)
        .where(Cluster.idea_id == idea.id).order_by(ProblemDefinition.id.desc()).limit(1)
    )
    return service.with_problem(None, d.hmw_text, d.id) if d else service.parts(None)


def may_send(db: Session, idea: Idea, m: Meeting | None) -> bool:
    """AI 없이 넣은 회의나 마인드맵에서 온 글은 사용자가 누를 때만 보낸다."""
    if m is not None:
        return any(i.source == "ai" for i in m.items)
    topic = mindmaps.topic_of(db, idea)
    return topic is None or mindmaps.ai_was_ok(db, topic.mindmap)


def out(db: Session, idea: Idea) -> QuickOut:
    q = began(db, idea)
    m, _ = source_item(db, idea)
    mission = db.get(Mission, q["ids"]["mission"]) if q["ids"].get("mission") else None
    return QuickOut(
        steps=[QuickStepOut(key=s, pick=q["picks"].get(s), options=q["options"].get(s, [])) for s in service.used(q)],
        now=service.now(q), auto=may_send(db, idea, m), meeting_id=m.id if m else None,
        mission_id=mission.id if mission and mission.status == "todo" else None,
    )


def save(db: Session, state: AppState, idea: Idea, q: dict) -> None:
    """고른 것을 긴 길이 쓰는 기록으로 남긴다. 다시 부르면 만들어 둔 것을 고친다."""
    picks, ids = q["picks"], q["ids"]
    of = {"idea_id": idea.id, "user_id": idea.user_id}

    def mine(model, key):
        return db.get(model, ids[key]) if ids.get(key) else None

    def add(key, row):
        db.add(row)
        db.flush()
        ids[key] = row.id
        return row

    pain = picks.get("pain")
    if pain:
        card = mine(ProblemCard, "pain")
        if card is None:
            add("pain", ProblemCard(**of, text=pain["text"], source=pain["source"], embedding=safe_embed(state, pain["text"])))
        elif card.text != pain["text"]:
            card.text, card.source, card.embedding = pain["text"], pain["source"], safe_embed(state, pain["text"])

    problem = picks.get("problem")
    if problem is None or problem.get("stale"):
        return
    need = pain["text"] if pain else idea.raw_text
    insight = problem["why"] or "추천에서 골라 정한 문제"
    d = mine(ProblemDefinition, "definition")
    if d is None:
        c = Cluster(**of, name=need[:80], statement=need)
        db.add(c)
        db.flush()
        for card_id in db.scalars(select(ProblemCard.id).where(ProblemCard.idea_id == idea.id)).all():
            db.add(ClusterMember(cluster_id=c.id, problem_card_id=card_id))
        d = add("definition", ProblemDefinition(
            cluster_id=c.id, user_id=idea.user_id, who=mindmaps.DEFAULT_WHO, need=need, insight=insight, hmw_text=problem["text"], source="quick"))
    elif d.hmw_text != problem["text"]:
        if d.source in ("quick", "mindmap"):
            d.hmw_text = problem["text"]
            if d.source == "quick":
                d.need, d.insight = need, insight
        else:  # 긴 길에서 직접 쓴 정의는 고치지 않고 새 버전으로 남긴다
            d = add("definition", ProblemDefinition(
                cluster_id=d.cluster_id, user_id=idea.user_id, who=d.who, need=d.need, insight=d.insight,
                hmw_text=problem["text"], version=d.version + 1, source="quick"))

    solution = picks.get("solution")
    if solution is None or solution.get("stale"):
        return
    s = mine(Solution, "solution")
    if s is None or s.definition_id != d.id:
        s = add("solution", Solution(
            definition_id=d.id, user_id=idea.user_id, text=solution["text"], source=solution["source"], embedding=safe_embed(state, solution["text"])))
    elif s.text != solution["text"]:
        s.text, s.source, s.embedding = solution["text"], solution["source"], safe_embed(state, solution["text"])

    if service.now(q) is not None:
        return
    # 결론까지 왔다
    card = mine(OneLineCard, "card")
    if card is None or card.definition_id != d.id:
        add("card", OneLineCard(user_id=idea.user_id, definition_id=d.id, sentence=s.text, solution_ids=[s.id], source=solution["source"]))
    else:
        card.sentence, card.solution_ids = s.text, [s.id]
    step = picks["next"]["text"]
    m, item = source_item(db, idea)
    if m is not None:
        if item.kind != "decided":
            item.kind, item.asked = "decided", item.text
        item.text, item.status, item.source = s.text, "ok", "user"
        todo = mine(Todo, "todo")
        if todo is None or todo.meeting_id != m.id:
            add("todo", Todo(user_id=idea.user_id, meeting_id=m.id, item_id=item.id, text=step))
        else:
            todo.text = step
        return
    mission = mine(Mission, "mission")
    if mission is not None and mission.status == "todo":
        mission.text = step
    elif mission is None or mission.text != step:  # 이미 해 본 일은 그대로 두고 새로 만든다
        add("mission", Mission(**of, kind="try", text=step))


@router.get("/ideas/{idea_id}/quick", response_model=QuickOut)
def read(idea_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return out(db, growing_idea(db, user, idea_id))


@router.put("/ideas/{idea_id}/quick/{step}", response_model=QuickOut)
def pick(
    idea_id: int, step: QuickStep, body: QuickPickIn,
    db: Session = Depends(get_db), user: User = Depends(current_user), state: AppState = Depends(get_state),
):
    idea = growing_idea(db, user, idea_id)
    if not body.text.strip():
        raise HTTPException(400, "한 줄 적어 주세요")
    q = began(db, idea)
    if step in ("solution", "next") and any(s not in q["picks"] for s in service.used(q)[: service.used(q).index(step)]):
        raise HTTPException(400, "앞 단계를 먼저 골라 주세요")
    q = service.put(q, step, body.text)
    if service.now(q) is None:
        save(db, state, idea, q)
    idea.quick = q
    db.commit()
    return out(db, idea)


@router.post("/ideas/{idea_id}/quick/keep", response_model=QuickOut)
def keep(idea_id: int, db: Session = Depends(get_db), user: User = Depends(current_user), state: AppState = Depends(get_state)):
    """긴 길로 옮겨 가기 전에 지금까지 고른 것을 카드·풀 문제·해결책으로 남긴다."""
    idea = growing_idea(db, user, idea_id)
    q = began(db, idea)
    save(db, state, idea, q)
    idea.quick = q
    db.commit()
    return out(db, idea)


@router.post("/ideas/{idea_id}/quick/{step}/options", response_model=QuickOut)
async def suggest(
    idea_id: int, step: QuickStep, more: bool = False,
    db: Session = Depends(get_db), user: User = Depends(current_user), state: AppState = Depends(get_state),
):
    """이 단계에서 고를 추천 3개. 한 번 받은 것은 남겨 두고, more일 때만 새로 받는다."""
    idea = growing_idea(db, user, idea_id)
    q = began(db, idea)
    if q["options"].get(step) and not more:
        return out(db, idea)
    if idea.from_meeting and state.llm.credit()[2] == "out":
        raise HTTPException(503, {"code": "no_credit", "message": "충전해 둔 AI 사용 금액을 다 써서 추천을 받을 수 없어요. 직접 적어 주세요."})
    leaning = service.before(q, step)
    shown = q["shown"].get(step, [])
    m, item = source_item(db, idea)
    cards = db.scalars(
        select(ProblemCard.text).where(ProblemCard.idea_id == idea.id, ProblemCard.text != idea.raw_text).order_by(ProblemCard.id.desc()).limit(NOTES)
    ).all()
    notes = ([item.quote] if item and item.quote else []) + [f"- {t}" for t in cards if t not in leaning.values()]
    decided = [f"- {i.text}" for i in m.items if i.kind == "decided" and i.status != "dropped" and i.id != item.id] if m else []
    data = None
    try:
        data, _ = await asyncio.wait_for(
            generate_structured(
                db, state, user, f"quick_{step}", "idea", idea.id,
                {
                    "topic": hide_private(idea.raw_text),
                    "notes": hide_private("\n".join(notes)) or "(없음)",
                    "decided": hide_private("\n".join(decided)) or "(없음)",
                    "picks": hide_private("\n".join(f"- {NAMES[s]}: {t}" for s, t in leaning.items())) or "(없음)",
                    "shown": hide_private("\n".join(f"- {s}" for s in shown)) or "(없음)",
                },
                f"짧은 길: {NAMES[step]}",
                lambda d: None if len(service.options(d, shown)) >= 2 else "고를 추천이 모자람",
                keep_output=not idea.from_meeting,  # 회의에서 나온 말은 기록에 남기지 않는다
            ),
            timeout=state.settings.meeting_options_wait_sec,
        )
    except Exception as e:  # noqa: BLE001  시간 초과 등
        log.warning("짧은 길 추천 실패: %s", type(e).__name__)
        db.rollback()
    if data is None:
        raise HTTPException(503, {"code": "ai_failed", "message": "추천을 받지 못했어요. 직접 적거나 잠시 뒤 다시 해 주세요."})
    # 기다리는 동안 앞 단계를 바꿨으면 이 추천은 맞지 않는다
    db.refresh(idea)
    q = began(db, idea)
    if service.before(q, step) == leaning:
        found = service.options(data, shown)
        q["options"][step] = found
        q["shown"][step] = (q["shown"].get(step, []) + [o["text"] for o in found])[-service.SHOWN_MAX:]
        idea.quick = q
        db.commit()
    return out(db, idea)
