"""짧은 길: 힘든 점과 해결책은 마인드맵에 여러 개 모으고, 풀 문제와 결론은 하나로 좁힌다 (services/quick.py).

고른 것은 카드·풀 문제·해결책으로도 남겨서, 언제든 질문에 답하는 긴 길로 이어 갈 수 있다.
회의에서 온 안건이면 결론은 그 회의의 정한 것이 된다. 결론 뒤의 작은 시험은 하고 싶을 때만 하고, 고르면 할 일이 된다.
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
    Mindmap,
    MindmapNode,
    Mission,
    OneLineCard,
    ProblemCard,
    ProblemDefinition,
    Solution,
    Todo,
    User,
)
from app.schemas import (
    NODE_TEXT_MAX,
    QuickBranchIn,
    QuickGather,
    QuickOnIn,
    QuickOut,
    QuickPickIn,
    QuickStep,
    QuickStepOut,
    QuickWriteIn,
    TrialOut,
)
from app.services import decks
from app.services import quick as service
from app.services import trial
from app.services.mindmap.keywords import hide_private
from app.services.questions import generate_structured

log = logging.getLogger("quick")
router = APIRouter(tags=["quick"])

NOTES = 10  # AI에 함께 보낼 카드 수
NAMES = {"pain": "골라 둔 힘든 점", "problem": "풀 문제", "ideas": "모은 해결책", "solution": "고른 해결책", "next": "작게 해 볼 일"}


def source_item(db: Session, idea: Idea) -> tuple[Meeting, MeetingItem] | tuple[None, None]:
    """회의에서 온 안건이면 그 회의와 항목."""
    row = db.execute(
        select(Meeting, MeetingItem).join(MeetingItem, MeetingItem.meeting_id == Meeting.id)
        .where(MeetingItem.idea_id == idea.id, Meeting.user_id == idea.user_id).order_by(MeetingItem.id.desc()).limit(1)
    ).first()
    return (row[0], row[1]) if row else (None, None)


def began(db: Session, idea: Idea) -> dict:
    """긴 길로 키우던 주제면 카드로 가져온 가지와 가장 최근에 정한 풀 문제부터 이어 간다."""
    if idea.quick is not None:
        return service.parts(idea.quick)
    topic = mindmaps.topic_of(db, idea)
    q = service.parts({"out": [n.id for n in mindmaps.subtree(topic.mindmap, topic.id)[1:] if not n.card_id]} if topic else None)
    d = db.scalar(
        select(ProblemDefinition).join(Cluster, Cluster.id == ProblemDefinition.cluster_id)
        .where(Cluster.idea_id == idea.id).order_by(ProblemDefinition.id.desc()).limit(1)
    )
    return service.with_problem(q, d.hmw_text, d.id) if d else q


# ---------------- 모으기: 주제의 마인드맵 ----------------
def branches(db: Session, idea: Idea, q: dict) -> dict[str, list[MindmapNode]] | None:
    """주제 아래 가지 = 힘든 점, 풀 문제 가지 아래 = 떠올린 방법. 맵에서 더하거나 고친 것도 그대로 따라온다. 맵이 없으면 None."""
    topic = mindmaps.topic_of(db, idea)
    if topic is None:
        return None
    hidden = mindmaps.packed(topic.mindmap)[0] 
    kids: dict[int, list[MindmapNode]] = {}
    for n in topic.mindmap.nodes:
        kids.setdefault(n.parent_id, []).append(n)
    hub = q["ids"].get("hub")

    def under(top: int) -> list[MindmapNode]:
        found = list(kids.get(top, []))
        for n in found:  # 도는 동안 아래 가지가 뒤에 붙는다
            if n.id != hub and n.idea_id is None:  # 다른 주제로 키우는 가지의 아래는 그 주제의 것이다
                found += kids.get(n.id, [])
        return [n for n in found if n.id != hub and n.id not in hidden]  # 고르지 않은 가지도 함께

    known = {n.id for n in topic.mindmap.nodes}
    return {"pain": under(topic.id), "ideas": under(hub) if hub in known else []}


def listed(db: Session, idea: Idea, q: dict) -> dict[str, list[dict]]:
    """화면과 AI에 줄 모은 것. 맵을 지웠으면 남겨 둔 사본(번호는 임시)."""
    found = branches(db, idea, q)
    if found is None:
        return {s: [{"id": -i, **b} for i, b in enumerate(q["kept"].get(s, []), start=1)] for s in service.GATHER}
    off, heads = set(q["out"]), set(q["heads"])
    return {
        s: [
            {"id": n.id, "text": n.text, "source": n.source, "on": n.id not in off, "head": n.id in heads,
             "under": n.parent_id if n.parent_id in heads else None}
            for n in found[s] if s == "pain" or n.id not in off
        ]
        for s in service.GATHER
    }


def chosen(have: list[dict]) -> list[dict]:
    return [b for b in have if b["on"] and not b["head"]]


def grow_branch(db: Session, parent: MindmapNode, text: str, source: str) -> MindmapNode:
    m = parent.mindmap
    if len(m.nodes) >= mindmaps.MAX_NODES:
        raise HTTPException(400, f"마인드맵의 가지는 {mindmaps.MAX_NODES}개까지 만들 수 있어요")
    n = MindmapNode(mindmap_id=m.id, parent_id=parent.id, position=mindmaps.last_position(db, parent.id), text=text[:NODE_TEXT_MAX], source=source)
    db.add(n)
    db.flush()
    mindmaps.remember(m, "add", [{"id": n.id}])
    db.flush()
    db.refresh(m)
    return n


def place(db: Session, idea: Idea, q: dict, step: str) -> MindmapNode:
    """모은 것이 달릴 가지. 맵이 없으면 이 주제를 가운데 둔 맵을 만든다."""
    topic = mindmaps.topic_of(db, idea)
    lost = {} if topic else q["kept"]
    if topic is None:
        q["out"], q["heads"] = [], []  # 지운 맵의 가지 번호는 더 쓰지 않는다
        q["ids"].pop("hub", None)
        m = Mindmap(user_id=idea.user_id, origin="user", from_meeting=idea.from_meeting)
        topic = MindmapNode(text=idea.raw_text[:NODE_TEXT_MAX], source="user", idea_id=idea.id)
        m.nodes.append(topic)
        db.add(m)
        db.flush()
        for b in lost.get("pain", []):
            n = grow_branch(db, topic, b["text"], b["source"])
            if not b["on"]:
                q["out"].append(n.id)
    if step == "pain" and not lost.get("ideas"):
        return topic
    hub = next((n for n in topic.mindmap.nodes if n.id == q["ids"].get("hub")), None)
    if hub is None:
        hub = grow_branch(db, topic, q["picks"]["problem"]["text"], "user")
        q["ids"]["hub"] = hub.id
        for b in lost.get("ideas", []):
            grow_branch(db, hub, b["text"], b["source"])
    return topic if step == "pain" else hub


def changed(db: Session, idea: Idea, q: dict, step: str) -> None:
    now = listed(db, idea, q)
    q["kept"] = {s: [{"text": b["text"], "source": b["source"], "on": b["on"]} for b in now[s] if not b["head"]] for s in service.GATHER}
    service.gathered(q, step, [b["text"] for b in chosen(now[step])])
    idea.quick = q
    db.commit()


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
    topic = mindmaps.topic_of(db, idea)
    have = listed(db, idea, q)
    used = service.used(q)

    def options(step: str) -> list[dict]:
        taken = [b["text"] for b in have.get(step, [])]
        return [o for o in q["options"].get(step, []) if not any(service.same(o["text"], t) for t in taken)]

    return QuickOut(
        steps=[QuickStepOut(key=s, used=s in used, pick=q["picks"].get(s), options=options(s), asked=bool(q["options"].get(s))) for s in service.STEPS],
        now=service.now(q), branches=have, map_id=topic.mindmap_id if topic else None,
        cards=q["cards"], deck=decks.size("ideas"),
        auto=may_send(db, idea, m), meeting_id=m.id if m else None,
        mission_id=mission.id if mission and mission.status == "todo" and "next" in q["picks"] else None,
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

    found = branches(db, idea, q)
    unused = {*q["out"], *q["heads"]}
    for n in found["pain"] if found else []:
        if n.card_id is None and n.id not in unused:
            row = ProblemCard(**of, text=n.text, source="ai" if n.source == "ai" else "user", embedding=safe_embed(state, n.text))
            db.add(row)
            db.flush()
            n.card_id = row.id

    problem = picks.get("problem")
    if problem is None or problem.get("stale"):
        return
    have = listed(db, idea, q)
    hurts = chosen(have["pain"])
    need = " / ".join(b["text"] for b in hurts[:3]) if "pain" in picks and hurts else idea.raw_text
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
    rows = {x.text: x for x in db.scalars(select(Solution).where(Solution.definition_id == d.id)).all()}
    for b in have["ideas"]:
        if b["text"] not in rows:
            rows[b["text"]] = Solution(
                definition_id=d.id, user_id=idea.user_id, text=b["text"], source="ai" if b["source"] == "ai" else "user", embedding=safe_embed(state, b["text"]))
            db.add(rows[b["text"]])
    db.flush()
    if service.now(q) is not None:
        return
    # 결론까지 왔다
    s = rows.get(solution["text"])
    if s is None:  # 고른 뒤에 맵에서 지웠거나 고친 해결책
        s = Solution(definition_id=d.id, user_id=idea.user_id, text=solution["text"], embedding=safe_embed(state, solution["text"]))
        db.add(s)
        db.flush()
    card = mine(OneLineCard, "card")
    if card is None or card.definition_id != d.id:
        add("card", OneLineCard(user_id=idea.user_id, definition_id=d.id, sentence=s.text, solution_ids=[s.id], source=s.source))
    else:
        card.sentence, card.solution_ids = s.text, [s.id]
    m, item = source_item(db, idea)
    if m is not None:
        if item.kind != "decided":
            item.kind, item.asked = "decided", item.text
        item.text, item.status, item.source = s.text, "ok", "user"
    if "next" not in picks:
        return
    step = picks["next"]["text"]
    if m is not None:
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


def need_first(q: dict, step: str) -> None:
    """앞에서 정해야 하는 것이 비어 있으면 막는다. 풀 문제는 바로 적어도 된다."""
    order = [*service.used(q), "next"]
    if step not in ("pain", "problem") and any(s not in q["picks"] for s in order[: order.index(step)]):
        raise HTTPException(400, "앞 단계를 먼저 정해 주세요")


@router.get("/ideas/{idea_id}/quick", response_model=QuickOut)
def read(idea_id: int, db: Session = Depends(get_db), user: User = Depends(current_user), state: AppState = Depends(get_state)):
    idea = growing_idea(db, user, idea_id)
    q = service.parts(idea.quick)
    if "solution" in q["picks"] and service.now(q) is None and not q["ids"].get("card"):  # '먼저 해 볼 일'이 꼭 필요하던 때에 거기서 멈춘 주제
        save(db, state, idea, q)
        idea.quick = q
        db.commit()
    return out(db, idea)


@router.post("/ideas/{idea_id}/quick/trial", response_model=TrialOut)
async def advise(
    idea_id: int, asked: bool = False, db: Session = Depends(get_db), user: User = Depends(current_user), state: AppState = Depends(get_state),
):
    """정한 결론을 작게 시험해 볼 만한가."""
    idea = growing_idea(db, user, idea_id)
    picks = began(db, idea)["picks"]
    m, item = source_item(db, idea)
    if "solution" not in picks or not (asked or may_send(db, idea, m)):
        return trial.NONE
    return await trial.advise(
        db, state, user, ("idea", idea.id), topic=picks["problem"]["text"], conclusion=picks["solution"]["text"],
        notes=item.quote or "" if item else "", private=idea.from_meeting,
    )


@router.put("/ideas/{idea_id}/quick/{step}", response_model=QuickOut)
def pick(
    idea_id: int, step: QuickStep, body: QuickPickIn,
    db: Session = Depends(get_db), user: User = Depends(current_user), state: AppState = Depends(get_state),
):
    idea = growing_idea(db, user, idea_id)
    q = began(db, idea)
    texts = {k: [b["text"] for b in chosen(v)] for k, v in listed(db, idea, q).items()}
    text = " / ".join(texts[step]) if step in service.GATHER else body.text
    if not text.strip():
        raise HTTPException(400, "하나 이상 골라 주세요" if step in service.GATHER else "한 줄 적어 주세요")
    need_first(q, step)
    if step == "solution" and not any(service.same(text, t) for t in texts["ideas"]):
        raise HTTPException(400, "모은 것 가운데 하나를 골라 주세요")
    q = service.put(q, step, text)
    if step == "ideas" and len(texts["ideas"]) == 1:  # 하나뿐이면 고를 것이 없다
        q = service.put(q, "solution", texts["ideas"][0])
    topic = mindmaps.topic_of(db, idea)
    hub = next((n for n in topic.mindmap.nodes if n.id == q["ids"].get("hub")), None) if topic and step == "problem" else None
    if hub is not None:
        hub.text = q["picks"]["problem"]["text"][:NODE_TEXT_MAX]
    if service.now(q) is None:
        save(db, state, idea, q)
    idea.quick = q
    db.commit()
    return out(db, idea)


@router.post("/ideas/{idea_id}/quick/{step}/branches", response_model=QuickOut)
def add_branch(idea_id: int, step: QuickGather, body: QuickBranchIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """추천을 담거나 내 생각을 더한다. 이 주제의 마인드맵에 가지로 달린다."""
    idea = growing_idea(db, user, idea_id)
    text = " ".join(body.text.split())
    if not text:
        raise HTTPException(400, "생각을 적어 주세요")
    q = began(db, idea)
    need_first(q, step)
    if not any(service.same(text, b["text"]) for b in listed(db, idea, q)[step]):  # 두 번 담아도 하나
        from_ai = any(service.same(text, o["text"]) for o in q["options"].get(step, []) + [{"text": c["example"]} for c in q["cards"]])
        grow_branch(db, place(db, idea, q, step), text, "ai" if from_ai else "user")
        changed(db, idea, q, step)
    return out(db, idea)


@router.post("/ideas/{idea_id}/quick/{step}/write", response_model=QuickOut)
async def write(
    idea_id: int, step: QuickGather, body: QuickWriteIn,
    db: Session = Depends(get_db), user: User = Depends(current_user), state: AppState = Depends(get_state),
):
    """생각나는 대로 막 적은 글을 마인드맵 가지로. 힘든 점은 비슷한 것끼리 묶어 펼쳐 두고, 그중 필요한 것을 고르게 한다."""
    idea = growing_idea(db, user, idea_id)
    need_first(began(db, idea), step)
    found = service.thoughts(body.text)
    if not found:
        raise HTTPException(400, "떠오르는 것을 적어 주세요")
    groups = [("", found)]
    m, _ = source_item(db, idea)
    paid_out = idea.from_meeting and state.llm.credit()[2] == "out"
    if step == "pain" and (len(found) >= service.SORT_FROM or len(body.text) > 150) and may_send(db, idea, m) and not paid_out:
        try:
            data, _ = await asyncio.wait_for(
                generate_structured(
                    db, state, user, "quick_sort", "idea", idea.id,
                    {"topic": hide_private(idea.raw_text), "text": hide_private(body.text)}, "짧은 길: 막 적은 글 나누기",
                    lambda d: None if service.sort(d, body.text) else "나눈 것이 없음",
                    keep_output=not idea.from_meeting,
                ),
                timeout=state.settings.meeting_options_wait_sec,
            )
            groups = service.sort(data, body.text) if data else groups
        except Exception as e:  # noqa: BLE001  AI가 안 되면 줄과 문장으로만 나눈다
            log.warning("막 적은 글 나누기 실패: %s", type(e).__name__)
            db.rollback()
        db.refresh(idea)
    q = began(db, idea)
    need_first(q, step)
    have = [b["text"] for b in listed(db, idea, q)[step]]
    top = place(db, idea, q, step)
    pick_later = step == "pain" and sum(len(items) for _, items in groups) > 1  # 하나뿐이면 고를 것이 없다
    for title, items in groups:
        items = [t for t in items if not any(service.same(t, h) for h in have)]
        if not items:
            continue
        parent = top
        if title:
            parent = grow_branch(db, top, title, "ai")
            q["heads"].append(parent.id)
        for t in items:
            n = grow_branch(db, parent, t, "user")
            if pick_later:
                q["out"].append(n.id)
    changed(db, idea, q, step)
    return out(db, idea)


@router.patch("/ideas/{idea_id}/quick/pain/branches/{branch_id}", response_model=QuickOut)
def choose_branch(idea_id: int, branch_id: int, body: QuickOnIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """펼쳐 둔 힘든 점 가운데 필요한 것만 고른다."""
    idea = growing_idea(db, user, idea_id)
    q = began(db, idea)
    at = next((i for i, b in enumerate(listed(db, idea, q)["pain"]) if b["id"] == branch_id and not b["head"]), None)
    if at is None:
        raise HTTPException(404, "가지를 찾을 수 없어요")
    place(db, idea, q, "pain")  # 맵을 지웠으면 되살려 놓고 고른다
    n = branches(db, idea, q)["pain"][at]
    q["out"] = [i for i in q["out"] if i != n.id] + ([] if body.on else [n.id])
    changed(db, idea, q, "pain")
    return out(db, idea)


@router.delete("/ideas/{idea_id}/quick/ideas/branches/{branch_id}", response_model=QuickOut)
def drop_branch(idea_id: int, branch_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """모은 것에서 뺀다. 여기서 더한 가지는 맵에서도 지우고, 전부터 있던 가지나 아래에 딸린 가지가 있으면 맵에는 남긴다."""
    idea = growing_idea(db, user, idea_id)
    q = began(db, idea)
    at = next((b["text"] for b in listed(db, idea, q)["ideas"] if b["id"] == branch_id), None)
    if at is None:
        raise HTTPException(404, "가지를 찾을 수 없어요")
    place(db, idea, q, "ideas")  # 맵을 지웠으면 되살려 놓고 뺀다
    n = next(n for n in branches(db, idea, q)["ideas"] if n.text == at and n.id not in q["out"])
    m = n.mindmap
    if n.source in ("ai", "user") and n.card_id is None and n.idea_id is None and len(mindmaps.subtree(m, n.id)) == 1:
        mindmaps.remember(m, "delete", [mindmaps.snapshot(n)])
        mindmaps.drop(m, n.id)
        db.flush()
    else:
        q["out"].append(n.id)
    changed(db, idea, q, "ideas")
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


async def draw(
    db: Session, state: AppState, user: User, way: str, cards: list[dict], *, ai: bool, asked: bool, private: bool,
    target: tuple[str, int], topic: str, notes: str, decided: str, shown: list[str], tier: str | None = None,
) -> list[dict]:
    """이 상황의 카드를 더 쌓는다. ai가 아니거나 AI가 안 되면 정해 둔 질문으로. asked면 정해 둔 질문을 안건에 맞춰 달라고 누른 것이다.

    private면 회의에서 나온 말이라, 충전한 금액을 다 썼을 때 부르지 않고 AI가 낸 글도 기록에 남기지 않는다.
    """
    if asked:
        while cards and cards[-1]["fixed"]:
            cards = cards[:-1]
    left, count = decks.hand(way, [c["name"] for c in cards])
    dealt = lambda d: decks.deal(d, left, count, decks.DECKS[way].get("in_order", False))  # noqa: E731
    if not left:
        return cards
    data = None
    if ai and not (private and state.llm.credit()[2] == "out"):
        try:
            data, _ = await asyncio.wait_for(
                generate_structured(
                    db, state, user, "cards", *target,
                    {
                        "topic": hide_private(topic), "need": decks.DECKS[way]["need"], "example": decks.DECKS[way]["example"],
                        "notes": hide_private(notes) or "(없음)", "decided": hide_private(decided) or "(없음)", "cards": decks.listed(left),
                        "count": count, "order": decks.order_rule(way),
                        "shown": hide_private("\n".join(f"- {s}" for s in [*shown, *(c["example"] for c in cards)] if s)) or "(없음)",
                    },
                    f"안건 카드: {way}", lambda d: None if sum(c["fixed"] for c in dealt(d)) < count / 2 else "쓸 카드가 모자람",
                    tier=tier, keep_output=not private,
                ),
                timeout=state.settings.meeting_options_wait_sec,
            )
        except Exception as e:  # noqa: BLE001  시간 초과 등
            log.warning("안건 카드 실패: %s", type(e).__name__)
            db.rollback()
    if asked and data is None:
        raise HTTPException(503, {"code": "ai_failed", "message": "지금은 맞춘 카드를 받지 못했어요. 이 질문으로 이어 가거나 잠시 뒤 다시 눌러 주세요."})
    return cards + dealt(data)


def material(db: Session, idea: Idea, m: Meeting | None, item: MeetingItem | None, have: dict) -> tuple[list[str], list[str]]:
    """AI에 함께 줄 자료: (회의에서 나온 말과 카드, 그 회의에서 정한 것)."""
    cards = db.scalars(
        select(ProblemCard.text).where(ProblemCard.idea_id == idea.id, ProblemCard.text != idea.raw_text).order_by(ProblemCard.id.desc()).limit(NOTES)
    ).all()
    known = {b["text"] for b in have["pain"]}
    notes = ([item.quote] if item and item.quote else []) + [f"- {t}" for t in cards if t not in known]
    return notes, [f"- {i.text}" for i in m.items if i.kind == "decided" and i.status != "dropped" and i.id != item.id] if m else []


@router.post("/ideas/{idea_id}/quick/ideas/cards", response_model=QuickOut)
async def more_cards(
    idea_id: int, asked: bool = False, db: Session = Depends(get_db), user: User = Depends(current_user), state: AppState = Depends(get_state),
):
    """풀 문제에 맞춘 아이디어 카드를 세 장 더."""
    idea = growing_idea(db, user, idea_id)
    q = began(db, idea)
    need_first(q, "ideas")
    leaning, have = service.before(q, "ideas"), listed(db, idea, q)
    m, item = source_item(db, idea)
    notes, decided = material(db, idea, m, item, have)
    cards = await draw(
        db, state, user, "ideas", q["cards"], ai=asked or may_send(db, idea, m), asked=asked, private=idea.from_meeting, target=("idea", idea.id),
        topic=leaning["problem"], notes="\n".join([f"- 주제: {idea.raw_text}", *notes]), decided="\n".join(decided), shown=[b["text"] for b in have["ideas"]],
    )
    db.refresh(idea)  # 기다리는 동안 담은 것을 덮지 않게
    q = began(db, idea)
    if service.before(q, "ideas") == leaning:  # 그사이 풀 문제를 바꿨으면 맞지 않는 카드다
        q["cards"] = cards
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
    if step not in ("pain", "problem"):
        raise HTTPException(400, "이 단계에는 추천이 없어요")
    q = began(db, idea)
    need_first(q, step)
    if q["options"].get(step) and not more:
        return out(db, idea)
    if idea.from_meeting and state.llm.credit()[2] == "out":
        raise HTTPException(503, {"code": "no_credit", "message": "충전해 둔 AI 사용 금액을 다 써서 추천을 받을 수 없어요. 직접 적어 주세요."})
    leaning = service.before(q, step)
    have = listed(db, idea, q)
    shown = q["shown"].get(step, []) + [b["text"] for b in have.get(step, [])]
    m, item = source_item(db, idea)
    notes, decided = material(db, idea, m, item, have)
    if step in service.GATHER:
        notes += [f"- 사용자가 모은 것: {b['text']}" for b in have[step][:NOTES] if not b["head"]]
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
