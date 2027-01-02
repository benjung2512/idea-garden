"""마인드맵: 더블 다이아몬드에 들어오기 전, 생각을 먼저 펼치는 곳.

1. 직접 만들기 (POST /mindmaps) 또는 글에서 자동으로 만들기 (POST /mindmaps/from-text)
   - 그 전에 글의 중점 몇 개를 보여 주고 어느 쪽에 집중할지 고르게 한다 (POST /mindmaps/focuses)
2. 가지를 더하고·고치고·옮기고·지우기, 최근 것부터 되돌리기 (POST /mindmaps/{id}/undo)
3. 가지 하나를 주제로 골라 더블 다이아몬드로 (POST /mindmaps/{id}/start)
   - to=discover: 첫 번째 다이아부터
   - to=develop: 충분히 펼쳤다고 사용자가 느끼면 두 번째 다이아로 바로. 앱이 판단하거나 권하지 않는다.
"""
import asyncio
import logging
from collections import defaultdict
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.common import get_state, own_idea
from app.api.discover import idea_out
from app.core.db import get_db
from app.core.security import current_user
from app.deps import AppState
from app.models import Cluster, ClusterMember, Idea, Mindmap, MindmapEdit, MindmapNode, ProblemCard, ProblemDefinition, QuestionLog, User
from app.schemas import (
    IdeaMapOut,
    IdeaOut,
    MapReturnIn,
    NODE_TEXT_MAX,
    NodeDetail,
    MapFocusesOut,
    MapProblemsIn,
    MapProblemsOut,
    MindmapFileIn,
    MindmapIn,
    MindmapOut,
    MindmapStartIn,
    MindmapStartOut,
    MindmapSummary,
    NodeIn,
    NodeOut,
    NodePatch,
)
from app.services import quick, rewards
from app.services.mindmap import Node, build_map, details, keywords, near_mains, problems
from app.services.mindmap.recent import RecentTrees
from app.services.questions import generate_structured

router = APIRouter(tags=["mindmap"])

log = logging.getLogger("mindmap")

recent = RecentTrees()

MAX_NODES = 300
PROBLEM_IDEAS = 10  # 문제 문장을 뽑을 때 AI에게 보여 줄 가지 수
DETAIL_NODES = 40  # 세부 내용을 한 번에 정리할 가지 수. 넘으면 다음에 열 때 이어서 한다
MAX_UNDO = 20  # 맵마다 되돌릴 수 있는 횟수
NO_AI_NOTICE = "지금은 AI가 바빠서 핵심 키워드 대신 원문에서 줄인 문장으로 만들었어요. 잠시 뒤 다시 넣으면 키워드로 만들 수 있어요."
DEFAULT_WHO = "이 불편을 겪는 사람"


def own_map(db: Session, user: User, map_id: int) -> Mindmap:
    m = db.get(Mindmap, map_id)
    if m is None or m.user_id != user.id:
        raise HTTPException(404, "마인드맵을 찾을 수 없어요")
    return m


def own_node(db: Session, user: User, node_id: int) -> MindmapNode:
    n = db.get(MindmapNode, node_id)
    if n is None or n.mindmap.user_id != user.id:
        raise HTTPException(404, "가지를 찾을 수 없어요")
    return n


def root_of(m: Mindmap) -> MindmapNode:
    return next(n for n in m.nodes if n.parent_id is None)


def packed(m: Mindmap) -> tuple[set[int], dict[int, str]]:
    """예전에 글로 만든 맵의 네 번째 층: (맵에 그리지 않을 가지들, 세 번째 가지 → 세부 내용에 이어 붙일 글).

    저장된 가지는 그대로 두고 보여 줄 때만 접는다. 직접 쓰거나 고친 가지, 주제나 카드로 이어진 가지와 그 위 가지는 접지 않는다.
    """
    if m.origin != "file":
        return set(), {}
    kids = defaultdict(list)
    for n in m.nodes:
        kids[n.parent_id].append(n)

    def plain(n: MindmapNode) -> bool:
        return n.source != "user" and not n.idea_id and not n.card_id and all(plain(c) for c in kids[n.id])

    def lines(n: MindmapNode, pad: str = "") -> list[str]:
        note = [f"{pad}  {line}" for line in (n.note or "").split("\n") if line.strip()]
        return [f"{pad}- {n.text}", *note, *(line for c in kids[n.id] for line in lines(c, pad + "  "))]

    hidden: set[int] = set()
    more: dict[int, str] = {}
    third = [c for root in kids[None] for main in kids[root.id] for c in kids[main.id]]
    for n in third:
        fold = [c for c in kids[n.id] if plain(c)]
        if fold:
            hidden |= {x.id for c in fold for x in subtree(m, c.id)}
            more[n.id] = "\n".join(line for c in fold for line in lines(c))
    return hidden, more


def full_note(n: MindmapNode, more: dict[int, str]) -> str | None:
    return "\n".join(t for t in (n.note, more.get(n.id)) if t) or None


def detail_of(n: MindmapNode, note: str | None) -> NodeDetail | None:
    """AI가 정리해 둔 것, 없으면 원문에서 고른 것."""
    core, points = (n.core, n.points or []) if n.core is not None else details.from_note(n.text, note)
    if not core and not points:
        return None
    return NodeDetail(core=core or None, points=points, quote=details.quote(note, core, points))


def last_level(m: Mindmap, hidden: set[int]) -> set[int]:
    """세부 내용을 정리해 보여 줄 가지: 세 번째 층부터, 그리고 아래 가지가 없는 큰 가지."""
    root = root_of(m).id
    mains = {n.id for n in m.nodes if n.parent_id == root}
    parents = {n.parent_id for n in m.nodes if n.id not in hidden}
    return {n.id for n in m.nodes if n.id != root and n.id not in hidden and (n.id not in mains or n.id not in parents)}


def undetailed(m: Mindmap) -> list[tuple[MindmapNode, str]]:
    """AI가 세부 내용을 정리할 가지들과 그 글."""
    if m.origin != "file":
        return []
    hidden, more = packed(m)
    last = last_level(m, hidden)
    return [(n, note) for n in m.nodes if n.id in last and n.core is None and (note := full_note(n, more))]


def map_out(db: Session, m: Mindmap) -> MindmapOut:
    db.refresh(m)
    hidden, more = packed(m)
    last = last_level(m, hidden)
    nodes = []
    for n in m.nodes:
        if n.id not in hidden:
            note = full_note(n, more)
            nodes.append(NodeOut(
                id=n.id, parent_id=n.parent_id, text=n.text, note=note, detail=detail_of(n, note) if n.id in last else None, source=n.source, idea_id=n.idea_id, card_id=n.card_id,
            ))
    return MindmapOut(
        id=m.id, title=root_of(m).text, origin=m.origin, file_name=m.file_name, node_count=len(nodes),
        created_at=m.created_at, nodes=nodes,
        undo=m.edits[-1].kind if m.edits else None,
        details_todo=bool(undetailed(m)) and ai_was_ok(db, m),
    )


def subtree(m: Mindmap, node_id: int) -> list[MindmapNode]:
    """이 가지와 그 아래 전부. 위 가지가 먼저 온다."""
    kids = defaultdict(list)
    for n in m.nodes:
        kids[n.parent_id].append(n)
    out = [n for n in m.nodes if n.id == node_id]
    for n in out:  # 도는 동안 아래 가지가 뒤에 붙는다
        out += kids[n.id]
    return out


def subtree_ids(m: Mindmap, node_id: int) -> set[int]:
    return {n.id for n in subtree(m, node_id)}


def drop(m: Mindmap, node_id: int) -> None:
    gone = subtree_ids(m, node_id)
    m.nodes = [n for n in m.nodes if n.id not in gone]


def snapshot(n: MindmapNode) -> dict:
    return {
        "id": n.id, "parent_id": n.parent_id, "position": n.position, "text": n.text, "note": n.note,
        "source": n.source, "idea_id": n.idea_id, "card_id": n.card_id, "core": n.core, "points": n.points,
    }


def idea_for(db: Session, state: AppState, user: User, n: MindmapNode) -> Idea:
    """이 가지에 이어진 기록. 없으면 가지의 글로 하나 남긴다."""
    idea = db.get(Idea, n.idea_id) if n.idea_id else None
    if idea is None:
        idea = Idea(user_id=user.id, raw_text=n.text, from_meeting=n.mindmap.from_meeting)
        db.add(idea)
        db.flush()
        n.idea_id = idea.id
        if n.source == "user":  # 직접 쓴 생각만 기록 리워드 (하루 상한은 그대로)
            rewards.grant_for_idea(db, state.settings, user.id, idea.id)
    return idea


def retitle_record(db: Session, n: MindmapNode, before: str) -> None:
    """중심 주제를 고치면 기록하기에 남긴 이름도 따라간다. 키우기 시작했거나 기록을 따로 고쳤으면 그대로 둔다."""
    idea = db.get(Idea, n.idea_id) if n.parent_id is None and n.idea_id else None
    if idea is not None and idea.growing_since is None and idea.raw_text == before:
        idea.raw_text = n.text


def remember(m: Mindmap, kind: str, nodes: list[dict]) -> None:
    """되돌릴 수 있게 바꾸기 전 모습을 남긴다."""
    m.edits = [*m.edits, MindmapEdit(kind=kind, nodes=nodes)][-MAX_UNDO:]


def last_position(db: Session, parent_id: int) -> int:
    return (db.scalar(select(func.max(MindmapNode.position)).where(MindmapNode.parent_id == parent_id)) or 0) + 1


# ---------------- 만들기 ----------------
@router.post("/mindmaps", response_model=MindmapOut)
def create_map(body: MindmapIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """빈 마인드맵. 메인 기록에서 시작하면 그 기록이 중심 주제가 되고, 이미 만든 것이 있으면 그것을 돌려준다."""
    if body.idea_id is not None:
        idea = own_idea(db, user, body.idea_id)
        root = db.scalar(select(MindmapNode).where(MindmapNode.idea_id == idea.id, MindmapNode.parent_id.is_(None)))
        if root is not None:
            return map_out(db, root.mindmap)
        text = idea.raw_text.strip()
    elif body.text and body.text.strip():
        idea, text = None, body.text.strip()
    else:
        raise HTTPException(400, "중심에 둘 생각을 적어 주세요")
    m = Mindmap(user_id=user.id, origin="user", from_meeting=idea is not None and idea.from_meeting)
    m.nodes.append(MindmapNode(text=text, source="user", idea_id=idea.id if idea else None))
    db.add(m)
    db.commit()
    return map_out(db, m)


async def name_with_ai(db: Session, state: AppState, user: User, tree: Node, focus: str, themed: bool, spoken: bool, tier: str | None = None) -> tuple[bool, list[QuestionLog]]:
    """묶어 둔 가지에 핵심 키워드를 붙인다. 실패해도 마인드맵은 원문에서 줄인 이름으로 만든다."""
    try:
        data, qlog = await asyncio.wait_for(
            generate_structured(
                db, state, user, "map_keywords", "mindmap", 0,
                {
                    "topic": keywords.hide_private(tree.title),
                    "origin": "녹음을 받아 적은 글" if spoken else "적은 글",
                    "focus": keywords.hide_private(focus) or "(없음)",
                    "outline": keywords.outline(tree),
                },
                f"가지 {len(keywords.branches(tree))}개",  # 넣은 글은 기록에 남기지 않는다
                keywords.check, tier=tier, keep_output=tier is None,
            ),
            timeout=state.settings.mindmap_ai_wait_sec,
        )
        if not data or not keywords.apply(tree, data, themed, spoken):
            return False, [qlog] if qlog else []
    except Exception as e:  # noqa: BLE001  시간 초과 등
        log.warning("마인드맵 키워드 실패: %s", type(e).__name__)
        db.rollback()
        return False, []
    return True, [q for q in (qlog, await shorten_with_ai(db, state, user, tree, themed, spoken, tier)) if q]


async def shorten_with_ai(db: Session, state: AppState, user: User, tree: Node, themed: bool, spoken: bool, tier: str | None = None) -> QuestionLog | None:
    """그러고도 문장으로 남은 가지만 모아 한 번 더 키워드로 줄인다. 실패하면 문장 그대로 둔다."""
    left = keywords.wordy(tree, themed)
    if not left:
        return None
    try:
        data, qlog = await asyncio.wait_for(
            generate_structured(
                db, state, user, "map_shorten", "mindmap", 0,
                {
                    "topic": keywords.hide_private(tree.title),
                    "origin": "녹음을 받아 적은 글" if spoken else "적은 글",
                    "used": keywords.hide_private(" / ".join(n.title for k, n in keywords.branches(tree).items() if k not in left)) or "(없음)",
                    "outline": keywords.outline(tree, left),
                },
                f"가지 {len(left)}개", keywords.check, tier=tier, keep_output=tier is None,
            ),
            timeout=state.settings.mindmap_shorten_wait_sec,
        )
        if data:
            keywords.shorten(tree, data, left, spoken)
        return qlog
    except Exception as e:  # noqa: BLE001  시간 초과 등
        log.warning("문장 가지 줄이기 실패: %s", type(e).__name__)
        db.rollback()
        return None


async def read_text(body: MindmapFileIn, user: User, state: AppState) -> Node:
    if not body.text.strip():
        raise HTTPException(400, "글이 비어 있어요")
    tree = await run_in_threadpool(
        recent.get, user.id, body.text, body.file_name, lambda: build_map(body.text, body.file_name, state.map_embedder.embed)
    )
    if not tree.children:
        raise HTTPException(400, "마인드맵으로 만들 내용을 찾지 못했어요")
    return tree


@router.post("/mindmaps/focuses", response_model=MapFocusesOut)
async def find_focuses(
    body: MindmapFileIn,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    """만들기 전에: 글을 크게 서너 덩어리로 묶은 중점. from-text에 그대로 주면 맵의 큰 가지가 된다."""
    tree = await read_text(body, user, state)
    data = None
    if body.use_ai:
        try:
            data, _ = await asyncio.wait_for(
                generate_structured(
                    db, state, user, "map_focus", "mindmap", 0,
                    {
                        "topic": keywords.hide_private(tree.title),
                        "origin": "녹음을 받아 적은 글" if body.spoken else "적은 글",
                        "outline": keywords.outline(tree),
                    },
                    f"가지 {len(keywords.branches(tree))}개", keywords.check_focuses,
                ),
                timeout=state.settings.mindmap_focus_wait_sec,
            )
        except Exception as e:  # noqa: BLE001  시간 초과 등
            log.warning("마인드맵 중점 실패: %s", type(e).__name__)
            db.rollback()
    near = await run_in_threadpool(near_mains, tree, state.map_embedder.embed)
    return {"focuses": keywords.focuses(tree, data, near)}


def save_tree(db: Session, user: User, tree: Node, file_name: str | None, from_meeting: bool = False) -> Mindmap:
    m = Mindmap(user_id=user.id, origin="file", file_name=file_name, from_meeting=from_meeting)
    db.add(m)
    db.flush()

    def add(n: Node, parent_id: int | None, position: int):
        row = MindmapNode(
            mindmap_id=m.id, parent_id=parent_id, position=position, text=n.title[:NODE_TEXT_MAX],
            note=n.units[0] if n.units else None, source=n.who,
        )
        db.add(row)
        db.flush()
        for i, c in enumerate(n.children, start=1):
            add(c, row.id, i)

    add(tree, None, 0)
    return m


@router.post("/mindmaps/from-text", response_model=MindmapOut)
async def create_from_text(
    body: MindmapFileIn,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    """글(다른 AI와의 대화 등) → 마인드맵. 원본 글은 저장하지 않는다.

    중심 주제 / 큰 가지 / 작은 가지. 장이 많은 문서는 중심 주제 / 큰 중점 / 장이고, 장의 내용은 장의 세부 내용이 된다.

    먼저 서버 안의 작은 임베딩 모델로 묶고, use_ai면 묶음마다 범용 AI가 핵심 키워드를 붙인다.
    """
    tree = await read_text(body, user, state)
    themed = keywords.gather(tree, [(" ".join(f.label.split()), f.ids) for f in body.focuses if f.label.strip()])
    focus = " ".join((body.focus or "").split())
    named, qlogs = await name_with_ai(db, state, user, tree, focus, themed, body.spoken) if body.use_ai else (True, [])
    m = save_tree(db, user, tree, body.file_name)
    for qlog in qlogs:
        qlog.target_id = m.id
    db.commit()
    out = map_out(db, m)
    out.notice = None if named else NO_AI_NOTICE
    return out


# ---------------- 보기·고치기 ----------------
@router.get("/mindmaps", response_model=list[MindmapSummary])
def list_maps(db: Session = Depends(get_db), user: User = Depends(current_user)):
    rows = db.execute(
        select(Mindmap, MindmapNode.text)
        .join(MindmapNode, (MindmapNode.mindmap_id == Mindmap.id) & MindmapNode.parent_id.is_(None))
        .where(Mindmap.user_id == user.id)
        .order_by(Mindmap.id.desc())
    ).all()
    return [MindmapSummary(id=m.id, title=t, origin=m.origin, node_count=len(m.nodes) - len(packed(m)[0]), created_at=m.created_at) for m, t in rows]


@router.get("/mindmaps/{map_id}", response_model=MindmapOut)
def get_map(map_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return map_out(db, own_map(db, user, map_id))


@router.delete("/mindmaps/{map_id}", status_code=204)
def delete_map(map_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    db.delete(own_map(db, user, map_id))  # 여기서 시작한 주제와 카드는 남는다
    db.commit()


@router.post("/mindmaps/{map_id}/nodes", response_model=MindmapOut)
def add_node(map_id: int, body: NodeIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    m = own_map(db, user, map_id)
    if body.parent_id not in {n.id for n in m.nodes}:
        raise HTTPException(400, "이 마인드맵의 가지가 아니에요")
    if len(m.nodes) >= MAX_NODES:
        raise HTTPException(400, f"가지는 {MAX_NODES}개까지 만들 수 있어요")
    if not body.text.strip():
        raise HTTPException(400, "생각을 적어 주세요")
    n = MindmapNode(
        mindmap_id=m.id, parent_id=body.parent_id, position=last_position(db, body.parent_id),
        text=body.text.strip(), source="user",
    )
    db.add(n)
    db.flush()
    remember(m, "add", [{"id": n.id}])
    db.commit()
    return map_out(db, m)


@router.patch("/mindmap-nodes/{node_id}", response_model=MindmapOut)
def edit_node(node_id: int, body: NodePatch, db: Session = Depends(get_db), user: User = Depends(current_user)):
    n = own_node(db, user, node_id)
    before = snapshot(n)
    if body.text is not None and body.text.strip() and body.text.strip() != n.text:
        n.text = body.text.strip()
        n.source = "user"  # 고쳐 썼으면 내 말이다
    if body.parent_id is not None and body.parent_id != n.parent_id:
        if n.parent_id is None:
            raise HTTPException(400, "중심 주제는 옮길 수 없어요")
        if body.parent_id not in {x.id for x in n.mindmap.nodes} or body.parent_id in subtree_ids(n.mindmap, n.id):
            raise HTTPException(400, "그 자리로는 옮길 수 없어요")
        n.position = last_position(db, body.parent_id)
        n.parent_id = body.parent_id
    if snapshot(n) != before:
        retitle_record(db, n, before["text"])
        remember(n.mindmap, "edit" if n.text != before["text"] else "move", [before])
    db.commit()
    return map_out(db, n.mindmap)


@router.delete("/mindmap-nodes/{node_id}", response_model=MindmapOut)
def delete_node(node_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """가지와 그 아래를 지운다."""
    n = own_node(db, user, node_id)
    m = n.mindmap
    if n.parent_id is None:
        raise HTTPException(400, "중심 주제는 지울 수 없어요")
    remember(m, "delete", [snapshot(x) for x in subtree(m, n.id)])
    drop(m, n.id)
    db.commit()
    return map_out(db, m)


@router.post("/mindmaps/{map_id}/undo", response_model=MindmapOut)
def undo(map_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """가장 최근에 바꾼 것 하나를 되돌린다. 최근 것부터 차례로 되돌리므로 위 가지와 번호가 늘 남아 있다."""
    m = own_map(db, user, map_id)
    if not m.edits:
        raise HTTPException(400, "되돌릴 것이 없어요")
    last = m.edits[-1]
    if last.kind == "add":
        drop(m, last.nodes[0]["id"])
    elif last.kind == "delete":
        for old in last.nodes:  # 그사이 지운 주제·카드와는 잇지 않는다
            idea = db.get(Idea, old["idea_id"]) if old["idea_id"] else None
            card = db.get(ProblemCard, old["card_id"]) if old["card_id"] else None
            db.add(MindmapNode(**{**old, "idea_id": idea and idea.id, "card_id": card and card.id}, mindmap_id=m.id))
            db.flush()
    else:
        old = last.nodes[0]
        n = db.get(MindmapNode, old["id"])
        text = n.text
        for key in ("text", "source", "parent_id", "position"):  # 그사이 시작한 주제는 그대로 둔다
            setattr(n, key, old[key])
        retitle_record(db, n, text)
    m.edits.remove(last)
    db.commit()
    return map_out(db, m)


@router.post("/mindmaps/{map_id}/details", response_model=MindmapOut)
async def fill_details(
    map_id: int, db: Session = Depends(get_db), user: User = Depends(current_user), state: AppState = Depends(get_state),
):
    """가지마다 핵심 내용과 세부 아이디어를 AI로 정리해 저장한다. 맵 하나에 한 번이면 되고, 실패하면 아무것도 바꾸지 않는다."""
    m = own_map(db, user, map_id)
    todo = undetailed(m)[:DETAIL_NODES] if ai_was_ok(db, m) else []
    if not todo:
        return map_out(db, m)
    ids, texts = [n.id for n, _ in todo], [(n.text, note) for n, note in todo]
    try:
        data, _ = await asyncio.wait_for(
            generate_structured(
                db, state, user, "map_details", "mindmap", m.id,
                {"topic": keywords.hide_private(root_of(m).text), "outline": details.outline(texts)},
                f"가지 {len(todo)}개", details.check,
            ),
            timeout=state.settings.mindmap_details_wait_sec,
        )
    except Exception as e:  # noqa: BLE001  시간 초과 등
        log.warning("세부 내용 정리 실패: %s", type(e).__name__)
        db.rollback()
        data = None
    m = own_map(db, user, map_id)
    db.refresh(m)
    if data:
        now = {n.id: n for n in m.nodes}  # 기다리는 동안 지우거나 고쳤을 수 있다
        for i, (core, points) in zip(ids, details.tidy(data, texts)):
            n = now.get(i)
            if n is not None:
                db.refresh(n)
                if n.core is None:
                    n.core, n.points = core, points
        db.commit()
    return map_out(db, m)


# ---------------- 기록하기로 ----------------
@router.post("/mindmaps/{map_id}/record", response_model=IdeaOut)
def record(map_id: int, db: Session = Depends(get_db), user: User = Depends(current_user), state: AppState = Depends(get_state)):
    """마인드맵을 기록하기 화면에 남긴다. 여러 번 불러도 기록은 하나다."""
    idea = idea_for(db, state, user, root_of(own_map(db, user, map_id)))
    db.commit()
    return idea_out(db, idea)


# ---------------- 더블 다이아몬드로 ----------------
def ai_was_ok(db: Session, m: Mindmap) -> bool:
    """이 맵의 글을 외부 AI로 보내도 된다고 했었나. 직접 만든 맵은 가입할 때의 동의를 따른다."""
    return m.origin != "file" or db.scalar(select(QuestionLog.id).where(
        QuestionLog.question_type == "map_keywords", QuestionLog.target_id == m.id, QuestionLog.user_id == m.user_id).limit(1)) is not None


@router.post("/mindmaps/{map_id}/problems", response_model=MapProblemsOut)
async def suggest_problems(
    map_id: int,
    body: MapProblemsIn,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    """바로 해결책으로 갈 때 "어떤 문제를 풀고 싶나요?"에 넣어 볼 문장과 고른 주제 설명. 고른 가지에서 뽑고, 저장하지 않는다."""
    m = own_map(db, user, map_id)
    below = subtree(m, body.node_id)
    if not below:
        raise HTTPException(400, "이 마인드맵의 가지가 아니에요")
    hidden, more = packed(m)
    topic, rest = below[0], [n for n in below[1:] if n.id not in hidden]
    if not body.use_ai and not ai_was_ok(db, m):
        return MapProblemsOut(problems=[], needs_ok=True)
    # 주제만 가져가면 위쪽 가지부터 몇 개를 본다
    chosen = ([n for n in rest if n.id in set(body.keep_ids)] or rest or [topic])[:PROBLEM_IDEAS]
    outline = problems.outline([(n.text, full_note(n, more)) for n in chosen])
    title = keywords.hide_private(topic.text)
    mains = " / ".join(keywords.hide_private(n.text) for n in rest if n.parent_id == topic.id)
    try:
        data, _ = await asyncio.wait_for(
            generate_structured(
                db, state, user, "map_problems", "mindmap", m.id,
                {"topic": title, "mains": mains or "(없음)", "outline": outline},
                f"생각 {len(chosen)}개",
                lambda d: None if problems.pick(d, title, outline) else "쓸 만한 문장 없음",
            ),
            timeout=state.settings.mindmap_focus_wait_sec,
        )
    except Exception as e:  # noqa: BLE001  시간 초과 등
        log.warning("문제 문장 실패: %s", type(e).__name__)
        db.rollback()
        data = None
    return {"about": problems.about(data, f"{title}\n{mains}\n{outline}"), "problems": problems.pick(data, title, outline)}


@router.post("/mindmaps/{map_id}/start", response_model=MindmapStartOut)
def start(
    map_id: int,
    body: MindmapStartIn,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    """가지 하나가 주제가 되고, 고른 가지들은 발견 카드가 된다. 같은 가지에서 다시 시작하면 같은 주제에 더해진다.

    to=develop이면 가져간 카드를 묶음 하나로 만들고, 사용자가 쓴 HMW로 문제 정의를 채워 발전 단계가 바로 열리게 한다.
    """
    m = own_map(db, user, map_id)
    by_id = {n.id: n for n in m.nodes}
    topic = by_id.get(body.node_id)
    if topic is None:
        raise HTTPException(400, "이 마인드맵의 가지가 아니에요")
    below = subtree_ids(m, topic.id) - {topic.id}
    if not set(body.keep_ids) <= below:
        raise HTTPException(400, "고른 가지 아래에 있는 생각만 가져갈 수 있어요")
    hmw = (body.hmw_text or "").strip()
    if body.to == "develop" and not hmw:
        raise HTTPException(400, "어떤 문제를 풀지 한 문장으로 적어 주세요")

    idea = idea_for(db, state, user, topic)
    if idea.growing_since is None:
        idea.growing_since = datetime.now(timezone.utc)
        idea.quick = {"out": sorted(below - set(body.keep_ids))}
    elif idea.quick is not None and body.keep_ids:  # 이번에 고른 가지도 모은 것에 넣는다
        idea.quick = {**idea.quick, "out": [i for i in idea.quick.get("out", []) if i not in set(body.keep_ids)]}

    # 주제 문장도 '키우기'와 같이 첫 카드가 된다
    wanted = [topic, *(n for n in m.nodes if n.id in set(body.keep_ids))]
    cards: dict[int, ProblemCard] = {}
    fresh: list[MindmapNode] = []
    for n in wanted:
        card = db.get(ProblemCard, n.card_id) if n.card_id else None
        if card is None and n is topic:  # 메인에서 이미 키우기 시작한 주제면 첫 카드가 있다
            card = db.scalar(select(ProblemCard).where(ProblemCard.idea_id == idea.id, ProblemCard.text == n.text))
        if card is not None and card.idea_id == idea.id:
            cards[n.id] = card
            n.card_id = card.id
        else:
            fresh.append(n)
    try:
        vectors = state.embedder.embed([n.text for n in fresh]) if fresh else []
    except Exception:  # noqa: BLE001  임베딩 실패가 시작을 막지 않게
        vectors = [None] * len(fresh)
    for n, v in zip(fresh, vectors):
        card = ProblemCard(
            idea_id=idea.id, user_id=user.id, text=n.text, embedding=v,
            source="ai" if n.source == "ai" else "user",
        )
        db.add(card)
        db.flush()
        cards[n.id] = card
        n.card_id = card.id

    definition = None
    if body.to == "develop":
        cl = Cluster(user_id=user.id, idea_id=idea.id, name=topic.text[:80], statement=topic.text)
        db.add(cl)
        db.flush()
        for c in {c.id for c in cards.values()}:
            db.add(ClusterMember(cluster_id=cl.id, problem_card_id=c))
        kept = [n.text for n in wanted[1:]][:8]
        definition = ProblemDefinition(
            cluster_id=cl.id, user_id=user.id, who=(body.who or "").strip() or DEFAULT_WHO, need=topic.text,
            insight="마인드맵에서 펼친 생각: " + (", ".join(kept) if kept else topic.text), hmw_text=hmw, source="mindmap",
        )
        db.add(definition)
        db.flush()
        if idea.quick is not None:
            idea.quick = quick.with_problem(idea.quick, hmw, definition.id)
    db.commit()
    return MindmapStartOut(idea=idea_out(db, idea), definition_id=definition.id if definition else None)


# ---------------- 가져온 생각 줄이기·더 가져오기 ----------------
def topic_of(db: Session, idea: Idea) -> MindmapNode | None:
    return db.scalar(select(MindmapNode).where(MindmapNode.idea_id == idea.id).order_by(MindmapNode.id).limit(1))


def returnable(db: Session, idea: Idea, topic: MindmapNode) -> tuple[dict[int, ProblemCard], list[int]]:
    """가져온 가지 가운데 (맵으로 되돌릴 수 있는 것: 번호 → 카드, 되돌리지 않을 것).

    되돌리면 카드는 없어지고 생각은 맵의 가지로만 남는다. 카드에만 있는 것(고친 글, 받은 질문, 직접 묶은 것)은 잃지 않게 막는다.
    """
    below = [n for n in subtree(topic.mindmap, topic.id)[1:] if n.card_id]
    cards = {c.id: c for c in db.scalars(select(ProblemCard).where(ProblemCard.id.in_([n.card_id for n in below]), ProblemCard.idea_id == idea.id))}
    skipped = select(ProblemDefinition.cluster_id).where(ProblemDefinition.source == "mindmap")  # 맵에서 바로 만든 묶음
    used = set(db.scalars(select(ClusterMember.problem_card_id).where(
        ClusterMember.problem_card_id.in_(cards), ClusterMember.cluster_id.not_in(skipped))))
    used |= set(db.scalars(select(QuestionLog.target_id).where(QuestionLog.target_type == "card", QuestionLog.target_id.in_(cards))))
    free, locked = {}, []
    for n in below:
        c = cards.get(n.card_id)
        if c is None:
            continue
        if c.id in used or c.text != n.text or c.lens or c.reverted_from:
            locked.append(n.id)
        else:
            free[n.id] = c
    return free, locked


@router.get("/ideas/{idea_id}/map", response_model=IdeaMapOut | None)
def idea_map(idea_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """이 주제가 마인드맵에서 왔으면 그 맵, 아니면 null."""
    idea = own_idea(db, user, idea_id)
    topic = topic_of(db, idea)
    if topic is None:
        return None
    return IdeaMapOut(map=map_out(db, topic.mindmap), node_id=topic.id, locked=returnable(db, idea, topic)[1])


@router.post("/ideas/{idea_id}/map/return", response_model=IdeaMapOut)
def return_to_map(idea_id: int, body: MapReturnIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """가져온 카드를 덜어 낸다. 생각은 마인드맵에 그대로 남아 있어 다시 가져올 수 있다."""
    idea = own_idea(db, user, idea_id)
    topic = topic_of(db, idea)
    free = returnable(db, idea, topic)[0] if topic else {}
    if not set(body.node_ids) <= set(free):
        raise HTTPException(400, "맵으로 되돌릴 수 없는 생각이 있어요")
    gone = [free[i].id for i in set(body.node_ids)]
    for m in db.scalars(select(ClusterMember).where(ClusterMember.problem_card_id.in_(gone))):
        db.delete(m)
    for n in topic.mindmap.nodes:
        if n.card_id in gone:
            n.card_id = None
    db.flush()
    for i in gone:
        db.delete(db.get(ProblemCard, i))
    db.commit()
    return idea_map(idea_id, db, user)
