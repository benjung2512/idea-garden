"""회의 도우미: 회의 글 → 항목 뽑기 → 한 화면에서 고치기 → 못 정한 것은 더블 다이아몬드로.

- AI는 후보만 낸다. 정한 것인지, 풀 문제인지, 누가 언제까지 할지는 사용자가 고른다.
- 회의 글은 OpenAI로만 보낸다(config/models.yaml의 meeting 등급). 회의에서 시작한 주제도 끝까지 같다.
- 녹음과 전체 글은 저장하지 않는다. 항목마다 근거가 된 말과 마인드맵만 남는다.
"""
import asyncio
import logging
from datetime import date

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.api import mindmaps, quick
from app.api.common import get_state
from app.api.discover import idea_out
from app.core.db import get_db
from app.core.security import current_user
from app.deps import AppState
from app.models import Cluster, Idea, Meeting, MeetingItem, Mindmap, MindmapNode, ProblemDefinition, Todo, User, utcnow
from app.schemas import (
    NODE_TEXT_MAX,
    AiBudget,
    AnsweredOut,
    BoardIn,
    BoardOut,
    BoardWay,
    CarryIn,
    ItemStartIn,
    ItemOption,
    ItemRoute,
    LeftItemOut,
    LeftoversOut,
    LineIn,
    LineOut,
    MeetingIn,
    MeetingItemIn,
    MeetingItemOut,
    MeetingItemPatch,
    MeetingOptions,
    MeetingOut,
    MeetingSummary,
    MindmapFileIn,
    MindmapStartIn,
    MindmapStartOut,
    OpenTodoOut,
    TodoIn,
    TodoOut,
    TodoPatch,
    TrialOut,
)
from app.services import decks
from app.services import meeting as service
from app.services import trial
from app.services.mindmap import keywords
from app.services.questions import generate_structured

router = APIRouter(tags=["meeting"])
log = logging.getLogger("meeting")

TIER = "meeting"
READING: set[int] = set()  # 지금 뒤에서 읽고 있는 회의. 서버가 다시 켜지면 비므로, 남은 "읽는 중"은 실패로 본다
NO_CREDIT_OPTIONS = "충전해 둔 AI 사용 금액을 다 써서 추천을 받을 수 없어요. 직접 적어 주세요."
NO_CREDIT = "충전해 둔 AI 사용 금액을 다 썼어요. 더 충전하기 전까지는 AI 없이 직접 정리할 수 있어요."


# ---------------- 찾기·내보내기 ----------------
def own_meeting(db: Session, user: User, meeting_id: int) -> Meeting:
    m = db.get(Meeting, meeting_id)
    if m is None or m.user_id != user.id:
        raise HTTPException(404, "회의를 찾을 수 없어요")
    return m


def own_item(db: Session, user: User, item_id: int) -> tuple[Meeting, MeetingItem]:
    item = db.get(MeetingItem, item_id)
    if item is None:
        raise HTTPException(404, "항목을 찾을 수 없어요")
    return own_meeting(db, user, item.meeting_id), item


def own_todo(db: Session, user: User, todo_id: int) -> Todo:
    t = db.get(Todo, todo_id)
    if t is None or t.user_id != user.id:
        raise HTTPException(404, "할 일을 찾을 수 없어요")
    return t


def map_of(db: Session, m: Meeting) -> Mindmap | None:
    return db.get(Mindmap, m.mindmap_id) if m.mindmap_id else None


def item_out(row: MeetingItem) -> MeetingItemOut:
    out = MeetingItemOut.model_validate(row)
    if row.kind == "open":
        r = service.seen(row.text, row.route)
        out.route = ItemRoute(**r) if r else None
        out.line = (row.board or {}).get(r["way"] if r else service.UNSURE, {}).get("line", "")
    return out


def meeting_out(db: Session, m: Meeting) -> MeetingOut:
    db.refresh(m)
    out = MeetingOut.model_validate(m)
    out.mindmap_id = m.mindmap_id if map_of(db, m) else None
    out.state = state_of(m)
    out.items = [item_out(i) for i in m.items]
    out.unread = [i.id for i in to_judge(m)]
    prev = db.get(Meeting, m.prev_id) if m.prev_id else None
    if prev is not None:
        out.before = leftovers(db, prev, m)
    return out


def ai_was_used(m: Meeting) -> bool:
    return any(i.source == "ai" or (i.quote and i.source == "user") for i in m.items)  # AI가 뽑은 것을 사용자가 고쳐도 말은 남는다


def to_judge(m: Meeting) -> list[MeetingItem]:
    """아직 상황을 판단하지 않은 못 정한 것. AI 없이 넣은 회의의 글은 보내지 않는다."""
    if state_of(m) != "ready" or not ai_was_used(m):
        return []
    return [i for i in m.items if i.kind == "open" and i.status in STILL_OPEN and service.unjudged(i.route)]


def take_back(db: Session, item: MeetingItem) -> None:
    """할 일이나 다음 회의, 키우기로 보낸 안건을 다시 꺼낸다."""
    if item.status == "todo":
        for t in db.scalars(select(Todo).where(Todo.item_id == item.id)):
            db.delete(t)
    if item.status == "growing":  # 주제는 키우기에 남고, 다시 찾으러 가면 이어진다
        item.board = {**(item.board or {}), "problem": {"idea": item.idea_id}}
        item.idea_id = None
    if item.status in ("todo", "skipped", "growing"):
        item.status = "ok"


# ---------------- 회의 잇기 ----------------
STILL_OPEN = ("new", "ok", "skipped", "todo", "growing")


def leftovers(db: Session, prev: Meeting, now: Meeting | None = None) -> LeftoversOut:
    """prev와 그 앞으로 이어진 회의에 남은 것. now를 주면 그 회의에서 이미 답하거나 끝낸 것도 함께."""
    chain, m = {}, prev
    while m is not None and m.id not in chain:
        chain[m.id] = m
        m = db.get(Meeting, m.prev_id) if m.prev_id else None
    opens = db.scalars(
        select(MeetingItem)
        .where(MeetingItem.meeting_id.in_(chain), MeetingItem.kind == "open", MeetingItem.status.in_(STILL_OPEN))
        .order_by(MeetingItem.id)
    ).all()
    undone = Todo.done_at.is_(None)
    todos = db.scalars(
        select(Todo)
        .outerjoin(MeetingItem, MeetingItem.id == Todo.item_id)
        # "정하기: …" 할 일은 못 정한 것으로 이미 보인다
        .where(Todo.meeting_id.in_(chain), or_(MeetingItem.id.is_(None), MeetingItem.kind != "open"))
        .where(or_(undone, Todo.done_at >= now.created_at) if now else undone)
        .order_by(Todo.due_on.is_(None), Todo.due_on, Todo.id)
    ).all()
    out = LeftoversOut(
        title=prev.title, held_on=prev.held_on,
        opens=[LeftItemOut(item=item_out(i), meeting_title=chain[i.meeting_id].title) for i in opens],
        todos=[OpenTodoOut(todo=TodoOut.model_validate(t), meeting_title=chain[t.meeting_id].title) for t in todos],
    )
    for i in now.items if now else []:
        old = db.get(MeetingItem, i.from_item_id) if i.from_item_id else None
        if old is not None:
            result = {"settled": "decided", "carried": "open"}.get(old.status, "closed")
            out.answered.append(AnsweredOut(item_id=i.id, was=old.text, result=result, text=i.text))
    return out


def release(db: Session, item: MeetingItem) -> None:
    """이번 회의에서 답한 것을 무르면 지난 회의의 항목이 다시 남은 것이 된다."""
    old = db.get(MeetingItem, item.from_item_id) if item.from_item_id else None
    item.from_item_id = None
    if old is None:
        return
    asks = db.scalars(select(Todo).where(Todo.item_id == old.id)).all()
    for t in asks:
        t.done_at = None
    old.status = "growing" if old.idea_id else "todo" if asks else "ok"


def state_of(m: Meeting) -> str:
    return "failed" if m.state == "reading" and m.id not in READING else m.state


def budget_of(state: AppState) -> AiBudget:
    spent, credit, level = state.llm.credit()
    return AiBudget(spent_usd=round(spent, 4), credit_usd=credit, level=level)


def available(state: AppState) -> bool:
    """임베딩을 Gemini로 하는 임시 서버에서는 회의 글이 무료 AI로 새어 나가므로 열지 않는다."""
    return state.settings.embedder != "gemini"


# ---------------- 회의 ----------------
@router.get("/meetings/options", response_model=MeetingOptions)
def options(user: User = Depends(current_user), state: AppState = Depends(get_state)):
    budget = budget_of(state)
    ready = state.settings.llm_mode == "fake" or bool(state.settings.openai_api_key)
    return MeetingOptions(available=available(state), ai=ready and budget.level != "out", budget=budget)


@router.get("/meetings", response_model=list[MeetingSummary])
def list_meetings(db: Session = Depends(get_db), user: User = Depends(current_user)):
    rows = db.scalars(select(Meeting).where(Meeting.user_id == user.id).order_by(Meeting.held_on.desc(), Meeting.id.desc())).all()
    return [
        MeetingSummary(
            id=m.id, title=m.title, held_on=m.held_on,
            decided=sum(i.kind == "decided" and i.status != "dropped" for i in m.items),
            open=sum(i.kind == "open" and i.status in ("new", "ok", "skipped") for i in m.items),
            todos_left=sum(t.done_at is None for t in m.todos), state=state_of(m),
        )
        for m in rows
    ]


@router.post("/meetings", response_model=MeetingOut)
async def create_meeting(
    body: MeetingIn, later: BackgroundTasks, db: Session = Depends(get_db), user: User = Depends(current_user), state: AppState = Depends(get_state),
):
    if not available(state):
        raise HTTPException(503, "이 서버에서는 회의를 정리할 수 없어요.")
    if not body.told:
        raise HTTPException(400, "참석자에게 녹음과 정리를 알렸는지 먼저 확인해 주세요")
    lines = service.to_lines(body.text)
    if not lines:
        raise HTTPException(400, "글이 비어 있어요")
    prev = own_meeting(db, user, body.prev_id) if body.prev_id is not None else None
    people = list(dict.fromkeys(p.strip() for p in body.people if p.strip())) or service.speakers(body.text)

    if body.use_ai and state.llm.credit()[2] == "out":
        raise HTTPException(503, {"code": "no_credit", "message": NO_CREDIT})

    title = " ".join((body.title or "").split())[:200]
    m = Meeting(
        user_id=user.id, title=title or f"{body.held_on.month}월 {body.held_on.day}일 회의", held_on=body.held_on, people=people,
        prev_id=prev.id if prev else None, state="reading" if body.use_ai else "ready",
    )
    db.add(m)
    db.flush()
    if body.use_ai:
        READING.add(m.id)
    db.commit()
    # 정리와 마인드맵은 뒤에서 함께 돈다. 폰을 잠그거나 연결이 끊겨도 이어지고, 마인드맵을 기다리지 않는다
    jobs = [(draw_map, state, user.id, m.id, body.text, body.spoken, body.use_ai)]
    if body.use_ai:
        jobs.append((read_items, state, user.id, m.id, lines, people, body.held_on, not title))
    later.add_task(together, jobs)
    return meeting_out(db, m)


async def together(jobs: list[tuple]):
    await asyncio.gather(*(job(*args) for job, *args in jobs))


async def read_items(state: AppState, user_id: int, meeting_id: int, lines: list[str], people: list[str], held_on: date, name_it: bool):
    db = next(get_db())
    try:
        data = None
        try:
            data, _ = await asyncio.wait_for(
                generate_structured(
                    db, state, db.get(User, user_id), "meeting_items", "meeting", meeting_id,
                    {
                        "held_on": held_on.isoformat(),
                        "people": ", ".join(people) or "(모름)",
                        "lines": keywords.hide_private(service.numbered(lines)),
                    },
                    f"문장 {len(lines)}개",  # 회의 글은 기록에 남기지 않는다
                    lambda d: service.check(d, lines, held_on, people),
                    tier=TIER, keep_output=False,
                ),
                timeout=state.settings.meeting_ai_wait_sec,
            )
        except Exception as e:  # noqa: BLE001  시간 초과 등
            log.warning("회의 항목 뽑기 실패: %s", type(e).__name__)
            db.rollback()
        db.expire_all()
        m = db.get(Meeting, meeting_id)
        if m is None or m.state != "reading":  # 기다리다 지웠거나 직접 적기로 했다
            return
        for f in service.pick(data or {}, lines, held_on, people):
            item = MeetingItem(meeting_id=m.id, kind=f.kind, text=f.text, quote=f.quote, who=f.who, due_on=f.due_on, route=f.route, source="ai")
            db.add(item)
            if f.kind == "todo":  # 말한 할 일은 바로 목록에 넣고, 틀린 것만 고치거나 지우게 한다
                item.status = "todo"
                db.flush()
                db.add(Todo(user_id=user_id, meeting_id=m.id, item_id=item.id, text=f.text, who=f.who, due_on=f.due_on))
        named = " ".join(str((data or {}).get("title") or "").split())[:200]
        if name_it and named:
            m.title = named
        m.state = "failed" if data is None else "ready"
        db.commit()
    finally:
        READING.discard(meeting_id)
        db.close()


async def draw_map(state: AppState, user_id: int, meeting_id: int, text: str, spoken: bool, use_ai: bool):
    """마인드맵을 못 만들어도 회의 정리에는 지장이 없다."""
    db = next(get_db())
    try:
        user = db.get(User, user_id)
        tree = await mindmaps.read_text(MindmapFileIn(text=text, spoken=spoken), user, state)
        qlogs = (await mindmaps.name_with_ai(db, state, user, tree, "", False, spoken, TIER))[1] if use_ai else []
        db.expire_all()
        m = db.get(Meeting, meeting_id)
        if m is None or m.mindmap_id is not None:  # 그사이 지웠거나, 못 정한 것을 키우며 새 맵이 생겼다
            return
        made = mindmaps.save_tree(db, user, tree, None, from_meeting=True)
        for q in qlogs:
            q.target_id = made.id
        m.mindmap_id = made.id
        db.commit()
    except HTTPException as e:
        log.info("회의 마인드맵 건너뜀: %s", e.detail)
    except Exception as e:  # noqa: BLE001
        log.warning("회의 마인드맵 실패: %s", type(e).__name__)
    finally:
        db.close()


@router.post("/meetings/{meeting_id}/routes", response_model=MeetingOut)
async def judge_items(
    meeting_id: int, db: Session = Depends(get_db), user: User = Depends(current_user), state: AppState = Depends(get_state),
):
    """예전에 정리했거나 직접 적은 안건의 상황과 맞춘 질문을 한 번에 판단한다. 못 하면 그대로 두고, 사용자 일을 막지 않는다."""
    m = own_meeting(db, user, meeting_id)
    asked = {i.id: i.text for i in to_judge(m)[:service.MOST_EACH]}
    if not asked or not available(state) or state.llm.credit()[2] == "out":
        return meeting_out(db, m)
    rows = [(i.id, i.text, i.quote or "") for i in m.items if i.id in asked]
    data = None
    try:
        data, _ = await asyncio.wait_for(
            generate_structured(
                db, state, user, "meeting_route", "meeting", m.id,
                {"title": keywords.hide_private(m.title), "items": "\n".join(f"[{n}] {keywords.hide_private(t + (chr(10) + q if q else ''))}" for n, t, q in rows)},
                f"안건 {len(rows)}개",
                lambda d: None if service.judge(d, rows) else "판단한 안건이 없음",
                tier=TIER, keep_output=False,
            ),
            timeout=state.settings.meeting_options_wait_sec,
        )
    except Exception as e:  # noqa: BLE001  시간 초과 등
        log.warning("안건 상황 판단 실패: %s", type(e).__name__)
        db.rollback()
    db.expire_all()
    for n, r in service.judge(data or {}, rows).items():
        item = db.get(MeetingItem, n)
        # 기다리는 동안 고쳤거나 상황을 바꿨으면 그대로 둔다
        if item is not None and item.kind == "open" and item.text == asked[n] and service.unjudged(item.route):
            item.route = r
    db.commit()
    return meeting_out(db, own_meeting(db, user, meeting_id))


@router.post("/meetings/{meeting_id}/by-hand", response_model=MeetingOut)
def by_hand(meeting_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """AI가 읽지 못했거나 기다리기 싫을 때: 빈 회의로 열어 직접 적는다."""
    m = own_meeting(db, user, meeting_id)
    m.state = "ready"
    db.commit()
    return meeting_out(db, m)


@router.get("/meetings/{meeting_id}", response_model=MeetingOut)
def get_meeting(meeting_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return meeting_out(db, own_meeting(db, user, meeting_id))


@router.delete("/meetings/{meeting_id}", status_code=204)
def delete_meeting(meeting_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """회의와 거기서 만든 마인드맵을 함께 지운다. 더블 다이아몬드로 보낸 주제는 남는다."""
    m = own_meeting(db, user, meeting_id)
    made = map_of(db, m)
    for i in m.items:
        release(db, i)
    # 뒤에 이어진 회의는 이 회의의 앞 회의로 잇는다
    db.execute(update(Meeting).where(Meeting.prev_id == m.id).values(prev_id=m.prev_id))
    db.execute(update(MeetingItem).where(MeetingItem.from_item_id.in_([i.id for i in m.items])).values(from_item_id=None))
    db.delete(m)
    db.flush()
    if made is not None:
        db.delete(made)
    db.commit()


@router.get("/meetings/{meeting_id}/leftovers", response_model=LeftoversOut)
def get_leftovers(meeting_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """이 회의에 이어서 다음 회의를 할 때 먼저 볼 것."""
    return leftovers(db, own_meeting(db, user, meeting_id))


@router.post("/meetings/{meeting_id}/carry", response_model=MeetingOut)
def carry(meeting_id: int, body: CarryIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    m = own_meeting(db, user, meeting_id)
    left = {x.item.id for x in leftovers(db, db.get(Meeting, m.prev_id)).opens} if m.prev_id else set()
    if body.item_id not in left:
        raise HTTPException(409, "이미 답했거나 지난 회의에 없는 항목이에요")
    old = db.get(MeetingItem, body.item_id)
    text = (body.text or "").strip()
    if body.to == "decided" and body.match_id is not None:
        found = next((i for i in m.items if i.id == body.match_id and i.kind == "decided" and i.from_item_id is None), None)
        if found is None:
            raise HTTPException(400, "이번 회의에서 정한 것이 아니에요")
        found.from_item_id, found.status = old.id, "ok"
    else:
        if body.to == "decided" and not text:
            raise HTTPException(400, "어떻게 정했는지 적어 주세요")
        new = MeetingItem(meeting_id=m.id, kind="open", text=old.text, options=old.options, route=old.route, board=old.board, status="ok", source="carry", from_item_id=old.id)
        if body.to == "decided":
            new.kind, new.text, new.asked = "decided", text, old.text
        elif body.to == "closed":
            new.status = "dropped"
        else:  # 키우던 생각이면 그대로 이어서 키운다
            new.quote, new.idea_id = old.quote, old.idea_id
            new.status = "growing" if old.idea_id else "ok"
        db.add(new)
    old.status = {"decided": "settled", "open": "carried", "closed": "closed"}[body.to]
    for t in db.scalars(select(Todo).where(Todo.item_id == old.id, Todo.done_at.is_(None))):
        t.done_at = utcnow()
    db.commit()
    return meeting_out(db, m)


@router.delete("/meeting-items/{item_id}/carry", response_model=MeetingOut)
def undo_carry(item_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """지난 회의에서 남은 것에 한 답을 무른다."""
    m, item = own_item(db, user, item_id)
    if item.from_item_id is None:
        raise HTTPException(400, "지난 회의에서 넘어온 항목이 아니에요")
    old = db.get(MeetingItem, item.from_item_id)
    moved_on = item.status in ("settled", "carried", "closed", "todo") or (item.idea_id and not (old and old.idea_id == item.idea_id))
    if moved_on:
        raise HTTPException(409, "이미 할 일이나 키우기로 이어져서 되돌릴 수 없어요")
    release(db, item)
    if item.source == "carry":
        db.delete(item)
    db.commit()
    return meeting_out(db, m)


# ---------------- 항목 ----------------
@router.post("/meetings/{meeting_id}/items", response_model=MeetingOut)
def add_item(meeting_id: int, body: MeetingItemIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    m = own_meeting(db, user, meeting_id)
    if not body.text.strip():
        raise HTTPException(400, "내용을 적어 주세요")
    # 직접 쓴 결론은 이미 확인한 것이다. 가정은 어떻게 할지 골라야 하므로 새 것으로 둔다
    db.add(MeetingItem(meeting_id=m.id, kind=body.kind, text=body.text.strip(), status="new" if body.kind == "assumption" else "ok"))
    db.commit()
    return meeting_out(db, m)


@router.patch("/meeting-items/{item_id}", response_model=MeetingOut)
def edit_item(item_id: int, body: MeetingItemPatch, db: Session = Depends(get_db), user: User = Depends(current_user)):
    m, item = own_item(db, user, item_id)
    if body.kind == "decided" and item.kind == "open":
        item.asked = item.text
    elif body.kind == "open" and item.asked:  # 잘못 골랐으면 못 정한 것으로 되돌린다
        item.text, item.asked = item.asked, None
    if body.text is not None and body.text.strip() and body.text.strip() != item.text:
        item.text, item.source = body.text.strip(), "user"
        item.route = None  # 글이 바뀌었으니 다시 판단한다
    if body.kind is not None and body.kind != item.kind:
        item.kind, item.status = body.kind, "ok"
    if body.status is not None:
        item.status = body.status
    if body.way is not None:
        take_back(db, item)
        item.route = service.turn(item.text, item.route, body.way)
    db.commit()
    return meeting_out(db, m)


@router.post("/meeting-items/{item_id}/options", response_model=list[ItemOption])
async def suggest(
    item_id: int, more: bool = False, db: Session = Depends(get_db), user: User = Depends(current_user), state: AppState = Depends(get_state),
):
    """못 정한 것 하나에 고를 수 있는 답 3개. 한 번 받은 것은 남겨 두고, more일 때만 새로 받는다."""
    m, item = own_item(db, user, item_id)
    if item.kind not in ("open", "idea"):
        raise HTTPException(400, "못 정한 것에만 추천을 받을 수 있어요")
    if item.options and not more:
        return item.options
    if not available(state):
        raise HTTPException(503, "이 서버에서는 추천을 받을 수 없어요.")
    if state.llm.credit()[2] == "out":
        raise HTTPException(503, {"code": "no_credit", "message": NO_CREDIT_OPTIONS})
    shown = [o["text"] for o in item.options]
    data = None
    try:
        data, _ = await asyncio.wait_for(
            generate_structured(
                db, state, user, "meeting_options", "meeting", m.id,
                {
                    "title": m.title,
                    "item": keywords.hide_private(item.text),
                    "quote": keywords.hide_private(item.quote or "(없음)"),
                    "decided": keywords.hide_private("\n".join(f"- {i.text}" for i in m.items if i.kind == "decided" and i.status != "dropped") or "(없음)"),
                    "shown": "\n".join(f"- {s}" for s in shown) or "(없음)",
                },
                "못 정한 것 1개",  # 회의에서 나온 말은 기록에 남기지 않는다
                lambda d: None if len(service.options(d, shown)) >= 2 else "고를 추천이 모자람",
                tier=TIER, keep_output=False,
            ),
            timeout=state.settings.meeting_options_wait_sec,
        )
    except Exception as e:  # noqa: BLE001  시간 초과 등
        log.warning("회의 추천 실패: %s", type(e).__name__)
        db.rollback()
    if data is None:
        raise HTTPException(503, {"code": "ai_failed", "message": "추천을 받지 못했어요. 직접 적거나 잠시 뒤 다시 해 주세요."})
    item.options = service.options(data, shown)
    db.commit()
    return item.options


# ---------------- 안건 하나: 펼치기 → 추리기 → 한 줄로 남기기 ----------------
def open_item(db: Session, user: User, item_id: int) -> tuple[Meeting, MeetingItem]:
    m, item = own_item(db, user, item_id)
    if item.kind not in ("open", "idea"):
        raise HTTPException(400, "못 정한 것만 펼쳐 볼 수 있어요")
    return m, item


def board_of(item: MeetingItem, way: str) -> dict:
    """적은 것은 방법을 바꿔도 그대로 있고, 카드와 한 줄은 방법마다 따로 둔다."""
    board = item.board or {}
    return {"line": "", "cards": [], "about": "", **board.get(way, {}), "notes": board.get("notes", [])}


def keep_board(item: MeetingItem, way: str, **change) -> None:
    item.board = {**(item.board or {}), way: {**(item.board or {}).get(way, {}), **change}}


def may_help(state: AppState, m: Meeting) -> bool:
    return available(state) and ai_was_used(m) and state.llm.credit()[2] != "out"


def board_out(state: AppState, m: Meeting, item: MeetingItem, way: str) -> BoardOut:
    board, centre, r = board_of(item, way), service.centre(item.text, item.route, way), service.seen(item.text, item.route)
    return BoardOut(
        centre=centre, notes=board["notes"], line=board["line"], deck=decks.size(way), auto=may_help(state, m),
        cards=board["cards"] if board["about"] == centre else [],  # 풀 문제가 바뀌었으면 카드도 새로
        choices=(r or {}).get("choices", []) if way == "choose" else [],
    )


@router.post("/meeting-items/{item_id}/board/{way}/cards", response_model=BoardOut)
async def more_cards(
    item_id: int, way: BoardWay, asked: bool = False, db: Session = Depends(get_db), user: User = Depends(current_user), state: AppState = Depends(get_state),
):
    """이 상황에 맞는 묶음에서 안건에 맞춘 카드를 더. AI 없이 넣은 회의면 사용자가 눌렀을 때만 보낸다."""
    m, item = open_item(db, user, item_id)
    now = board_out(state, m, item, way)
    cards = await quick.draw(
        db, state, user, way, [c.model_dump() for c in now.cards], ai=available(state) and (asked or now.auto), asked=asked, private=True,
        target=("meeting", m.id), topic=now.centre, notes="\n".join([item.quote or "", *(f"- 나온 답: {c}" for c in now.choices)]).strip(),
        decided="\n".join(f"- {i.text}" for i in m.items if i.kind == "decided" and i.status != "dropped"),
        shown=[n.text for n in now.notes], tier=TIER,
    )
    db.refresh(item)  # 기다리는 동안 적은 것을 덮지 않게
    keep_board(item, way, cards=cards, about=now.centre)
    db.commit()
    return board_out(state, m, item, way)


@router.get("/meeting-items/{item_id}/board/{way}", response_model=BoardOut)
def read_board(
    item_id: int, way: BoardWay, db: Session = Depends(get_db), user: User = Depends(current_user), state: AppState = Depends(get_state),
):
    """적어 둔 것과 받아 둔 카드. AI는 부르지 않는다."""
    m, item = open_item(db, user, item_id)
    return board_out(state, m, item, way)


@router.put("/meeting-items/{item_id}/board/{way}", status_code=204)
def save_board(item_id: int, way: BoardWay, body: BoardIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    _, item = open_item(db, user, item_id)
    item.board = {**(item.board or {}), "notes": [n.model_dump() for n in body.notes]}
    db.commit()


async def ask_board(db: Session, state: AppState, user: User, m: Meeting, item: MeetingItem, way: str, prompt: str, validator, **more) -> dict | None:
    if not available(state):
        return None
    try:
        data, _ = await asyncio.wait_for(
            generate_structured(
                db, state, user, prompt, "meeting", m.id,
                {
                    "way": service.ENDS[way], "item": keywords.hide_private(service.centre(item.text, item.route, way)),
                    "quote": keywords.hide_private(item.quote or "(없음)"), "notes": keywords.hide_private(service.outline(board_of(item, way)["notes"])) or "(아직 없음)", **more,
                },
                "안건 하나", validator, tier=TIER, keep_output=False,
            ),
            timeout=state.settings.meeting_options_wait_sec,
        )
        return data
    except Exception as e:  # noqa: BLE001  시간 초과 등
        log.warning("%s 실패: %s", prompt, type(e).__name__)
        db.rollback()
        return None


@router.post("/meeting-items/{item_id}/board/{way}/line", response_model=LineOut)
async def draft_line(
    item_id: int, way: BoardWay, db: Session = Depends(get_db), user: User = Depends(current_user), state: AppState = Depends(get_state),
):
    """펼친 것을 한 줄로 정리한 초안. AI 없이 넣은 회의이거나 적은 것이 없으면 빈 글로 두고 사용자가 적는다."""
    m, item = open_item(db, user, item_id)
    notes = board_of(item, way)["notes"]
    if not notes or not ai_was_used(m) or state.llm.credit()[2] == "out":
        return LineOut(line="")
    data = await ask_board(db, state, user, m, item, way, "board_line", lambda d: None if service.one_line(d.get("line")) else "빈 글")
    return LineOut(line=service.one_line((data or {}).get("line")))


@router.post("/meeting-items/{item_id}/board/{way}/done", response_model=MeetingOut)
def finish_board(item_id: int, way: BoardWay, body: LineIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """한 줄로 남긴다. 아이디어, 고른 것, 결론은 정한 것으로, 알아낸 것과 할 말은 다음 회의로."""
    m, item = open_item(db, user, item_id)
    line = service.one_line(body.line, 500)
    if not line:
        raise HTTPException(400, "한 줄 적어 주세요")
    keep_board(item, way, line=line)
    take_back(db, item)
    if item.kind == "idea":
        item.kind = "open"
    if way in ("ideas", "choose", "think"):
        item.kind, item.asked, item.text, item.status = "decided", item.text, line, "ok"
    else:
        item.route = service.turn(item.text, item.route, way)
        item.status = "skipped"
    db.commit()
    return meeting_out(db, m)


@router.post("/meeting-items/{item_id}/trial", response_model=TrialOut)
async def try_small(
    item_id: int, asked: bool = False, db: Session = Depends(get_db), user: User = Depends(current_user), state: AppState = Depends(get_state),
):
    """정한 것 하나를 작게 시험해 볼 만한가. AI 없이 넣은 회의면 사용자가 눌렀을 때만 보낸다."""
    m, item = own_item(db, user, item_id)
    if item.kind != "decided":
        raise HTTPException(400, "정한 것만 시험해 볼 수 있어요")
    if not available(state) or not (asked or ai_was_used(m)):
        return trial.NONE
    return await trial.advise(
        db, state, user, ("meeting", m.id), topic=item.asked or item.text, conclusion=item.text, notes=item.quote or "", private=True, tier=TIER)


@router.post("/meeting-items/{item_id}/problem", response_model=MeetingOut)
def problem_found(item_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """첫 번째 다이아에서 풀 문제를 정하고 돌아왔다. 그 문제를 가운데 두고 아이디어를 펼친다."""
    m, item = open_item(db, user, item_id)
    idea = db.get(Idea, item.idea_id) if item.idea_id else None
    hmw = idea and db.scalar(
        select(ProblemDefinition.hmw_text).join(Cluster, Cluster.id == ProblemDefinition.cluster_id)
        .where(Cluster.idea_id == idea.id).order_by(ProblemDefinition.id.desc()).limit(1)
    )
    if not hmw:
        raise HTTPException(400, "풀 문제를 먼저 정해 주세요")
    if item.kind == "idea":
        item.kind = "open"
    take_back(db, item)
    item.route = {**service.turn(item.text, item.route, "ideas"), "next": hmw}
    db.commit()
    return meeting_out(db, m)


def branch_for(made: Mindmap, item: MeetingItem) -> MindmapNode:
    """이 항목의 근거가 들어 있는 가장 아래 가지. 없으면 중심 주제."""
    kids = {n.parent_id for n in made.nodes}
    said = [line.split(": ", 1)[-1] for line in (item.quote or "").split("\n") if line]
    root = mindmaps.root_of(made)
    near = [n for n in made.nodes if n is not root and any(s in (n.note or "") for s in said)]
    return next((n for n in near if n.id not in kids), near[0] if near else root)


@router.post("/meeting-items/{item_id}/start", response_model=MindmapStartOut)
def start_item(
    item_id: int, body: ItemStartIn, db: Session = Depends(get_db), user: User = Depends(current_user), state: AppState = Depends(get_state),
):
    """못 정한 것 하나를 마인드맵의 가지로 달고, 마인드맵에서 시작할 때와 같은 길로 더블 다이아몬드에 들어간다."""
    m, item = own_item(db, user, item_id)
    if item.kind not in ("open", "idea"):
        raise HTTPException(400, "못 정한 것이나 더 볼 아이디어만 키울 수 있어요")
    if body.to == "develop" and not (body.hmw_text or "").strip():
        raise HTTPException(400, "어떤 문제를 풀지 한 문장으로 적어 주세요")
    idea = db.get(Idea, item.idea_id) if item.idea_id else None
    if idea is not None:  # 이미 키우는 중이면 그 주제를 연다
        return MindmapStartOut(idea=idea_out(db, idea))
    before = db.get(Idea, ((item.board or {}).get("problem") or {}).get("idea") or 0) if body.to == "discover" else None
    if before is not None:
        item.idea_id, item.status = before.id, "growing"
        db.commit()
        return MindmapStartOut(idea=idea_out(db, before))
    made = map_of(db, m)
    if made is None:
        made = Mindmap(user_id=user.id, origin="user", from_meeting=True)
        made.nodes.append(MindmapNode(text=m.title[:NODE_TEXT_MAX], source="file"))
        db.add(made)
        db.flush()
        m.mindmap_id = made.id
    parent = branch_for(made, item)
    node = MindmapNode(
        mindmap_id=made.id, parent_id=parent.id, position=mindmaps.last_position(db, parent.id),
        text=item.text[:NODE_TEXT_MAX], note=item.quote, source="file",
    )
    db.add(node)
    db.flush()
    db.refresh(made)
    item.status = "growing"
    said: list[MindmapNode] = []
    if body.to == "discover":  # 그때 나온 말은 첫 카드가 된다. 다시 적지 않게
        for at, text in enumerate(service.said(item.quote, item.text), start=1):
            n = MindmapNode(mindmap_id=made.id, parent_id=node.id, position=at, text=text[:NODE_TEXT_MAX], source="file")
            db.add(n)
            said.append(n)
        db.flush()
        db.refresh(made)
    out = mindmaps.start(made.id, MindmapStartIn(node_id=node.id, to=body.to, hmw_text=body.hmw_text, keep_ids=[n.id for n in said]), db, user, state)
    item.idea_id = out.idea.id
    idea = db.get(Idea, out.idea.id)
    if body.to == "discover":  # 발견 질문부터 여는 긴 길로
        idea.quick = None
        item.route = service.turn(item.text, item.route, "problem")
    db.commit()
    return MindmapStartOut(idea=idea_out(db, idea), definition_id=out.definition_id)


# ---------------- 할 일 ----------------
@router.post("/meetings/{meeting_id}/todos", response_model=MeetingOut)
def add_todo(meeting_id: int, body: TodoIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    m = own_meeting(db, user, meeting_id)
    if not body.text.strip():
        raise HTTPException(400, "할 일을 적어 주세요")
    if body.item_id is not None:
        item = db.get(MeetingItem, body.item_id)
        if item is None or item.meeting_id != m.id:
            raise HTTPException(400, "이 회의의 항목이 아니에요")
        item.status = "todo"
        if any(t.item_id == item.id for t in m.todos):  # 두 번 눌러도 하나
            db.commit()
            return meeting_out(db, m)
    db.add(Todo(user_id=user.id, meeting_id=m.id, item_id=body.item_id, text=body.text.strip(), who=(body.who or "").strip() or None, due_on=body.due_on))
    db.commit()
    return meeting_out(db, m)


@router.get("/todos/open", response_model=list[OpenTodoOut])
def open_todos(db: Session = Depends(get_db), user: User = Depends(current_user)):
    """안 끝난 할 일 전부. 마감이 가까운 것부터, 마감이 없는 것은 뒤에."""
    rows = db.execute(
        select(Todo, Meeting.title).join(Meeting, Meeting.id == Todo.meeting_id)
        .where(Todo.user_id == user.id, Todo.done_at.is_(None))
        .order_by(Todo.due_on.is_(None), Todo.due_on, Todo.id)
    ).all()
    return [OpenTodoOut(todo=TodoOut.model_validate(t), meeting_title=title) for t, title in rows]


@router.patch("/todos/{todo_id}", response_model=TodoOut)
def edit_todo(todo_id: int, body: TodoPatch, db: Session = Depends(get_db), user: User = Depends(current_user)):
    t = own_todo(db, user, todo_id)
    if body.text is not None and body.text.strip():
        t.text = body.text.strip()
    if "who" in body.model_fields_set:
        t.who = (body.who or "").strip() or None
    if "due_on" in body.model_fields_set:
        t.due_on = body.due_on
    if body.done is not None:
        t.done_at = utcnow() if body.done else None
    db.commit()
    return t


@router.delete("/todos/{todo_id}", status_code=204)
def delete_todo(todo_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    t = own_todo(db, user, todo_id)
    item = db.get(MeetingItem, t.item_id) if t.item_id else None
    if item is not None and item.status == "todo":  # 할 일에서 빼면 다시 고를 수 있게
        item.status = {"todo": "dropped", "assumption": "new"}.get(item.kind, "ok")
    db.delete(t)
    db.commit()
