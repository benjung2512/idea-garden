"""마인드맵: 더블 다이아몬드에 들어오기 전, 생각을 먼저 펼치는 곳.

1. 직접 만들기 (POST /mindmaps) 또는 글에서 자동으로 만들기 (POST /mindmaps/from-text)
2. 가지를 더하고·고치고·옮기고·지우기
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
from app.models import Cluster, ClusterMember, Idea, Mindmap, MindmapNode, ProblemCard, ProblemDefinition, QuestionLog, User
from app.schemas import (
    NODE_TEXT_MAX,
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
from app.services import rewards
from app.services.mindmap import Node, build_map, keywords
from app.services.questions import generate_structured

router = APIRouter(tags=["mindmap"])

log = logging.getLogger("mindmap")

MAX_NODES = 300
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


def map_out(db: Session, m: Mindmap) -> MindmapOut:
    db.refresh(m)
    return MindmapOut(
        id=m.id, title=root_of(m).text, origin=m.origin, file_name=m.file_name, node_count=len(m.nodes),
        created_at=m.created_at, nodes=[NodeOut.model_validate(n) for n in m.nodes],
    )


def subtree_ids(m: Mindmap, node_id: int) -> set[int]:
    """이 가지와 그 아래 전부."""
    kids = defaultdict(list)
    for n in m.nodes:
        kids[n.parent_id].append(n.id)
    out, todo = set(), [node_id]
    while todo:
        i = todo.pop()
        out.add(i)
        todo += kids[i]
    return out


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
    m = Mindmap(user_id=user.id, origin="user")
    m.nodes.append(MindmapNode(text=text, source="user", idea_id=idea.id if idea else None))
    db.add(m)
    db.commit()
    return map_out(db, m)


async def name_with_ai(db: Session, state: AppState, user: User, tree: Node) -> tuple[bool, QuestionLog | None]:
    """묶어 둔 가지에 핵심 키워드를 붙인다. 실패해도 마인드맵은 원문에서 줄인 이름으로 만든다."""
    try:
        data, qlog = await asyncio.wait_for(
            generate_structured(
                db, state, user, "map_keywords", "mindmap", 0,
                {"topic": keywords.hide_private(tree.title), "outline": keywords.outline(tree)},
                f"가지 {len(keywords.branches(tree))}개",  # 넣은 글은 기록에 남기지 않는다
                keywords.check,
            ),
            timeout=state.settings.mindmap_ai_wait_sec,
        )
        return bool(data) and keywords.apply(tree, data) > 0, qlog
    except Exception as e:  # noqa: BLE001  시간 초과 등
        log.warning("마인드맵 키워드 실패: %s", type(e).__name__)
        db.rollback()
        return False, None


@router.post("/mindmaps/from-text", response_model=MindmapOut)
async def create_from_text(
    body: MindmapFileIn,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    """글(다른 AI와의 대화 등) → 3단계 마인드맵. 원본 글은 저장하지 않는다.

    먼저 서버 안의 작은 임베딩 모델로 묶고, use_ai면 묶음마다 범용 AI가 핵심 키워드를 붙인다.
    """
    if not body.text.strip():
        raise HTTPException(400, "글이 비어 있어요")
    tree = await run_in_threadpool(build_map, body.text, body.file_name, state.map_embedder.embed)
    if not tree.children:
        raise HTTPException(400, "마인드맵으로 만들 내용을 찾지 못했어요")
    named, qlog = await name_with_ai(db, state, user, tree) if body.use_ai else (True, None)
    m = Mindmap(user_id=user.id, origin="file", file_name=body.file_name)
    db.add(m)
    db.flush()
    if qlog is not None:
        qlog.target_id = m.id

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
    db.commit()
    out = map_out(db, m)
    out.notice = None if named else NO_AI_NOTICE
    return out


# ---------------- 보기·고치기 ----------------
@router.get("/mindmaps", response_model=list[MindmapSummary])
def list_maps(db: Session = Depends(get_db), user: User = Depends(current_user)):
    count = select(func.count(MindmapNode.id)).where(MindmapNode.mindmap_id == Mindmap.id).correlate(Mindmap).scalar_subquery()
    rows = db.execute(
        select(Mindmap, MindmapNode.text, count)
        .join(MindmapNode, (MindmapNode.mindmap_id == Mindmap.id) & MindmapNode.parent_id.is_(None))
        .where(Mindmap.user_id == user.id)
        .order_by(Mindmap.id.desc())
    ).all()
    return [MindmapSummary(id=m.id, title=t, origin=m.origin, node_count=c, created_at=m.created_at) for m, t, c in rows]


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
    db.add(
        MindmapNode(
            mindmap_id=m.id, parent_id=body.parent_id, position=last_position(db, body.parent_id),
            text=body.text.strip(), source="user",
        )
    )
    db.commit()
    return map_out(db, m)


@router.patch("/mindmap-nodes/{node_id}", response_model=MindmapOut)
def edit_node(node_id: int, body: NodePatch, db: Session = Depends(get_db), user: User = Depends(current_user)):
    n = own_node(db, user, node_id)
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
    db.commit()
    return map_out(db, n.mindmap)


@router.delete("/mindmap-nodes/{node_id}", response_model=MindmapOut)
def delete_node(node_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """가지와 그 아래를 지운다."""
    n = own_node(db, user, node_id)
    m = n.mindmap
    if n.parent_id is None:
        raise HTTPException(400, "중심 주제는 지울 수 없어요")
    gone = subtree_ids(m, n.id)
    m.nodes = [x for x in m.nodes if x.id not in gone]
    db.commit()
    return map_out(db, m)


# ---------------- 더블 다이아몬드로 ----------------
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

    idea = db.get(Idea, topic.idea_id) if topic.idea_id else None
    if idea is None:
        idea = Idea(user_id=user.id, raw_text=topic.text)
        db.add(idea)
        db.flush()
        topic.idea_id = idea.id
        if topic.source == "user":  # 직접 쓴 생각만 기록 리워드 (하루 상한은 그대로)
            rewards.grant_for_idea(db, state.settings, user.id, idea.id)
    if idea.growing_since is None:
        idea.growing_since = datetime.now(timezone.utc)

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
    db.commit()
    return MindmapStartOut(idea=idea_out(db, idea), definition_id=definition.id if definition else None)
