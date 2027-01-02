"""Define 나머지: 역설·연결고리 질문, 평가 기준(사용자 먼저 → AI 의견), 문제 정의·HMW."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.common import get_state, own_cluster, own_question
from app.api.define import representative_cards
from app.core.db import get_db
from app.core.limits import check_daily_limit
from app.core.security import current_user
from app.deps import AppState
from app.models import (
    EVAL_CRITERIA,
    EVAL_CRITERIA_KO,
    Cluster,
    Evaluation,
    ProblemDefinition,
    QuestionLog,
    User,
)
from app.schemas import (
    DefinitionDraft,
    DefinitionIn,
    DefinitionOut,
    DefinitionState,
    EvalIn,
    EvalRow,
    LinkIn,
    QuestionOut,
    UnstickIn,
)
from app.services.questions import ask, ask_unstick, generate_structured

router = APIRouter(tags=["define"])


# ---------------- 공통: 묶음 요약 ----------------


def cluster_cards_text(c: Cluster) -> str:
    cards = representative_cards([m.card for m in c.members])
    return "\n".join(f"- {card.text}" for card in cards) or "(카드 없음)"


def cluster_whys_text(db: Session, c: Cluster) -> str:
    logs = db.scalars(
        select(QuestionLog)
        .where(
            QuestionLog.target_type == "cluster",
            QuestionLog.target_id == c.id,
            QuestionLog.question_type == "5whys",
            QuestionLog.answer_text.is_not(None),
        )
        .order_by(QuestionLog.id)
    ).all()
    return "\n".join(f"{i}. 왜: {q.question_text}\n   답: {q.answer_text}" for i, q in enumerate(logs, 1)) or "(없음)"


def cluster_vars(db: Session, c: Cluster) -> dict:
    return {
        "cluster_name": c.name,
        "statement": c.statement or "(아직 없음)",
        "cards": cluster_cards_text(c),
        "whys": cluster_whys_text(db, c),
    }


def summary_of(v: dict) -> str:
    return f"[묶음] {v['cluster_name']}: {v['statement']}\n[카드]\n{v['cards']}\n[5Whys]\n{v['whys']}"


def _questions(db: Session, user: User, qtype: str, target_type: str, target_id: int | None = None):
    q = select(QuestionLog).where(
        QuestionLog.user_id == user.id,
        QuestionLog.question_type == qtype,
        QuestionLog.target_type == target_type,
    )
    if target_id is not None:
        q = q.where(QuestionLog.target_id == target_id)
    return db.scalars(q.order_by(QuestionLog.id)).all()


# ---------------- 역설 질문 (묶음 하나) ----------------


@router.get("/clusters/{cluster_id}/paradox", response_model=list[QuestionOut])
def paradox_list(cluster_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    own_cluster(db, user, cluster_id)
    return _questions(db, user, "paradox", "cluster", cluster_id)


@router.post("/clusters/{cluster_id}/paradox", response_model=QuestionOut)
async def paradox_ask(
    cluster_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    c = own_cluster(db, user, cluster_id)
    if not c.members:
        raise HTTPException(400, "묶음에 카드를 하나 이상 넣어 주세요")
    check_daily_limit(db, user.id, state.settings.daily_ai_question_limit)
    prev = [q.question_text for q in _questions(db, user, "paradox", "cluster", c.id)]
    v = cluster_vars(db, c)
    asked = await ask(
        db, state, user, "paradox", "cluster", c.id, v, summary_of(v),
        previous_questions=prev, fixed_index=len(prev),
    )
    return asked.log


FIELD_QUESTIONS = {
    "who": "누구의 문제인가요?",
    "need": "그 사람은 무엇을 원하나요?",
    "insight": "무엇이 그걸 막고 있나요?",
    "hmw_text": "어떻게 하면 ~할 수 있을까?로 바꿔 보세요",
}


@router.post("/clusters/{cluster_id}/unstick", response_model=QuestionOut)
async def unstick(
    cluster_id: int, body: UnstickIn, db: Session = Depends(get_db), user: User = Depends(current_user), state: AppState = Depends(get_state),
):
    """풀 문제의 한 칸에서 막혔다. 모은 카드와 5 Whys의 말로 그 칸을 채울 쉬운 질문을 준다."""
    c = own_cluster(db, user, cluster_id)
    check_daily_limit(db, user.id, state.settings.daily_ai_question_limit)
    v = cluster_vars(db, c)
    wrote = [f"{FIELD_QUESTIONS[k]} {t.strip()}" for k in ("who", "need", "insight") if k != body.field and (t := getattr(body, k)).strip()]
    notes = "\n".join(["카드:", v["cards"], "5 Whys:", v["whys"], *(["지금까지 적은 것:", *wrote] if wrote else [])])
    log = await ask_unstick(db, state, user, "cluster", c.id, c.statement or c.name, notes, FIELD_QUESTIONS[body.field], (body.field,))
    db.commit()
    db.refresh(log)
    return log


# ---------------- 연결고리 질문 (묶음 여러 개) ----------------


@router.get("/links", response_model=list[QuestionOut])
def link_list(idea_id: int | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """연결고리 질문 목록. idea_id를 주면 그 주제의 묶음에서 나온 질문만."""
    qs = _questions(db, user, "link", "cluster_set")
    if idea_id is None:
        return qs
    ids = set(db.scalars(select(Cluster.id).where(Cluster.idea_id == idea_id, Cluster.user_id == user.id)))
    return [q for q in qs if q.target_id in ids]


@router.post("/links", response_model=QuestionOut)
async def link_ask(
    body: LinkIn,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    ids = sorted(set(body.cluster_ids))
    if len(ids) < 2:
        raise HTTPException(400, "묶음을 두 개 이상 골라 주세요")
    clusters = [own_cluster(db, user, i) for i in ids]
    if len({c.idea_id for c in clusters}) > 1:
        raise HTTPException(400, "같은 주제 안의 묶음끼리만 이어 볼 수 있어요")
    check_daily_limit(db, user.id, state.settings.daily_ai_question_limit)
    blocks = [
        f"[묶음 #{c.id}] {c.name}: {c.statement or '(한 문장 없음)'}\n{cluster_cards_text(c)}" for c in clusters
    ]
    text = "\n\n".join(blocks)
    prev = [q.question_text for q in _questions(db, user, "link", "cluster_set")]
    # target_id는 첫 묶음 id, 전체 묶음 목록은 context_summary 첫 줄에 남긴다.
    asked = await ask(
        db, state, user, "link", "cluster_set", ids[0], {"clusters": text},
        f"cluster_ids={ids}\n{text}", previous_questions=prev, fixed_index=len(prev),
    )
    return asked.log


# ---------------- 평가 기준 ----------------


def _eval_rows(db: Session, cluster_id: int) -> list[EvalRow]:
    existing = {
        e.criterion: e for e in db.scalars(select(Evaluation).where(Evaluation.cluster_id == cluster_id))
    }
    rows = []
    for k in EVAL_CRITERIA:
        e = existing.get(k)
        rows.append(
            EvalRow(
                criterion=k,
                label=EVAL_CRITERIA_KO[k],
                user_score=e.user_score if e else None,
                ai_score=e.ai_score if e else None,
                ai_reason=e.ai_reason if e else None,
            )
        )
    return rows


def _get_eval(db: Session, cluster_id: int, criterion: str) -> Evaluation:
    e = db.scalar(
        select(Evaluation).where(Evaluation.cluster_id == cluster_id, Evaluation.criterion == criterion)
    )
    if e is None:
        e = Evaluation(cluster_id=cluster_id, criterion=criterion)
        db.add(e)
    return e


@router.get("/clusters/{cluster_id}/evaluation", response_model=list[EvalRow])
def evaluation(cluster_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    own_cluster(db, user, cluster_id)
    return _eval_rows(db, cluster_id)


@router.put("/clusters/{cluster_id}/evaluation", response_model=list[EvalRow])
def evaluation_user(
    cluster_id: int, body: EvalIn, db: Session = Depends(get_db), user: User = Depends(current_user)
):
    own_cluster(db, user, cluster_id)
    for k, v in body.scores.items():
        if k not in EVAL_CRITERIA:
            raise HTTPException(400, f"모르는 기준: {k}")
        if not 1 <= v <= 5:
            raise HTTPException(400, "점수는 1~5")
        _get_eval(db, cluster_id, k).user_score = v
    db.commit()
    return _eval_rows(db, cluster_id)


def _validate_eval(data: dict) -> str | None:
    scores = data.get("scores")
    if not isinstance(scores, dict):
        return "scores 없음"
    for k in EVAL_CRITERIA:
        item = scores.get(k)
        if not isinstance(item, dict):
            return f"{k} 없음"
        s = item.get("score")
        if not isinstance(s, int) or not 1 <= s <= 5:
            return f"{k} 점수 형식"
        if not isinstance(item.get("reason"), str) or not item["reason"].strip():
            return f"{k} 이유 없음"
    return None


@router.post("/clusters/{cluster_id}/evaluation/ai", response_model=list[EvalRow])
async def evaluation_ai(
    cluster_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    """AI 의견. 사용자가 다섯 기준을 모두 매긴 뒤에만 열린다 (AI에는 사용자 점수를 보내지 않음)."""
    c = own_cluster(db, user, cluster_id)
    if any(r.user_score is None for r in _eval_rows(db, c.id)):
        raise HTTPException(400, "다섯 기준에 먼저 직접 점수를 매겨 주세요")
    v = cluster_vars(db, c)
    data, _ = await generate_structured(
        db, state, user, "evaluate", "cluster", c.id, v, summary_of(v), _validate_eval
    )
    if data is None:
        raise HTTPException(503, "지금은 AI 의견을 받을 수 없어요. 잠시 뒤 다시 해 주세요.")
    for k in EVAL_CRITERIA:
        e = _get_eval(db, c.id, k)
        e.ai_score = data["scores"][k]["score"]
        e.ai_reason = data["scores"][k]["reason"].strip()
    db.commit()
    return _eval_rows(db, c.id)


# ---------------- 문제 정의 · HMW ----------------


def _definitions(db: Session, cluster_id: int) -> list[ProblemDefinition]:
    return list(
        db.scalars(
            select(ProblemDefinition)
            .where(ProblemDefinition.cluster_id == cluster_id)
            .order_by(ProblemDefinition.version.desc())
        ).all()
    )


@router.get("/clusters/{cluster_id}/definition", response_model=DefinitionState)
def definition_state(cluster_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    own_cluster(db, user, cluster_id)
    ds = _definitions(db, cluster_id)
    return DefinitionState(latest=ds[0] if ds else None, versions=ds)


def _validate_def(data: dict) -> str | None:
    for k in ("who", "need", "insight", "hmw"):
        if not isinstance(data.get(k), str) or not data[k].strip():
            return f"{k} 없음"
    return None


@router.post("/clusters/{cluster_id}/definition/draft", response_model=DefinitionDraft)
async def definition_draft(
    cluster_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    """AI 초안 (저장하지 않음). 사용자가 고쳐서 저장한다."""
    c = own_cluster(db, user, cluster_id)
    v = cluster_vars(db, c)
    rows = [r for r in _eval_rows(db, c.id) if r.user_score]
    v["evaluation"] = ", ".join(f"{r.label} {r.user_score}점" for r in rows) or "(아직 없음)"
    data, qlog = await generate_structured(
        db, state, user, "define_hmw", "cluster", c.id, v, summary_of(v), _validate_def
    )
    if data is None:
        raise HTTPException(503, "지금은 초안을 만들 수 없어요. 직접 적어 볼까요?")
    return DefinitionDraft(
        who=data["who"].strip(),
        need=data["need"].strip(),
        insight=data["insight"].strip(),
        hmw_text=data["hmw"].strip(),
        draft_log_id=qlog.id,
    )


@router.post("/clusters/{cluster_id}/definition", response_model=DefinitionOut)
def definition_save(
    cluster_id: int, body: DefinitionIn, db: Session = Depends(get_db), user: User = Depends(current_user)
):
    """새 버전으로 저장한다 (이전 버전은 남는다)."""
    c = own_cluster(db, user, cluster_id)
    fields = {k: getattr(body, k).strip() for k in ("who", "need", "insight", "hmw_text")}
    source = "user"
    if body.draft_log_id:
        draft = own_question(db, user, body.draft_log_id).raw_output or {}
        same = (
            draft.get("who", "").strip() == fields["who"]
            and draft.get("need", "").strip() == fields["need"]
            and draft.get("insight", "").strip() == fields["insight"]
            and draft.get("hmw", "").strip() == fields["hmw_text"]
        )
        source = "ai" if same else "edited"
    version = (
        db.scalar(select(func.max(ProblemDefinition.version)).where(ProblemDefinition.cluster_id == c.id)) or 0
    ) + 1
    d = ProblemDefinition(cluster_id=c.id, user_id=user.id, version=version, source=source, **fields)
    db.add(d)
    db.commit()
    return d


@router.get("/definitions", response_model=list[DefinitionOut])
def my_definitions(idea_id: int | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """묶음마다 최신 버전 하나씩 (Develop 화면 목록). idea_id를 주면 그 주제의 것만."""
    q = select(ProblemDefinition).where(ProblemDefinition.user_id == user.id)
    if idea_id is not None:
        q = q.where(ProblemDefinition.cluster_id.in_(select(Cluster.id).where(Cluster.idea_id == idea_id)))
    all_defs = db.scalars(
        q.order_by(ProblemDefinition.cluster_id, ProblemDefinition.version.desc())
    ).all()
    latest: dict[int, ProblemDefinition] = {}
    for d in all_defs:
        latest.setdefault(d.cluster_id, d)
    return sorted(latest.values(), key=lambda d: -d.id)
