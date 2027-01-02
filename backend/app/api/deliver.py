"""Deliver: 결론 고르기(시험은 선택), NUF 점수(사용자), 가정 체크리스트(AI 초안 + 사용자 체크), 한 문장 카드(AI 초안 → 사용자 수정)."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api import quick
from app.api.common import get_state, own_question
from app.api.develop import _solutions, definition_text, own_definition, own_solution
from app.core.db import get_db
from app.core.security import current_user
from app.deps import AppState
from app.models import Cluster, Idea, OneLineCard, Solution, SolutionScore, User
from app.schemas import Assumption, CardDraft, CardIn, CardOutFinal, ScoreIn, ScoreOut, TrialOut
from app.services import trial
from app.services.questions import generate_structured

router = APIRouter(tags=["deliver"])


def _score_out(solution_id: int, sc: SolutionScore | None) -> ScoreOut:
    vals = (sc.new, sc.useful, sc.feasible) if sc else (None, None, None)
    return ScoreOut(
        solution_id=solution_id,
        new=vals[0],
        useful=vals[1],
        feasible=vals[2],
        total=sum(vals) if all(v is not None for v in vals) else None,
        assumptions=[Assumption(**a) for a in (sc.assumptions or [])] if sc else [],
    )


def _get_score(db: Session, solution_id: int) -> SolutionScore:
    sc = db.get(SolutionScore, solution_id)
    if sc is None:
        sc = SolutionScore(solution_id=solution_id, assumptions=[])
        db.add(sc)
    return sc


@router.post("/solutions/{solution_id}/trial", response_model=TrialOut)
async def advise(solution_id: int, db: Session = Depends(get_db), user: User = Depends(current_user), state: AppState = Depends(get_state)):
    """결론으로 고른 아이디어를 작게 시험해 볼 만한가."""
    s = own_solution(db, user, solution_id)
    d = own_definition(db, user, s.definition_id)
    idea = db.get(Idea, db.get(Cluster, d.cluster_id).idea_id)
    m, item = quick.source_item(db, idea)
    if not quick.may_send(db, idea, m):
        return trial.NONE
    return await trial.advise(
        db, state, user, ("solution", s.id), topic=d.hmw_text, conclusion=s.text, notes=item.quote or "" if item else "", private=idea.from_meeting)


# ---------------- NUF ----------------


@router.get("/definitions/{definition_id}/scores", response_model=list[ScoreOut])
def scores(definition_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    own_definition(db, user, definition_id)
    return [_score_out(s.id, db.get(SolutionScore, s.id)) for s in _solutions(db, definition_id)]


@router.put("/solutions/{solution_id}/score", response_model=ScoreOut)
def set_score(
    solution_id: int, body: ScoreIn, db: Session = Depends(get_db), user: User = Depends(current_user)
):
    s = own_solution(db, user, solution_id)
    sc = _get_score(db, s.id)
    for k in ("new", "useful", "feasible"):
        v = getattr(body, k)
        if v is not None:
            setattr(sc, k, v)
    if body.assumptions is not None:
        sc.assumptions = [a.model_dump() for a in body.assumptions]
    db.commit()
    return _score_out(s.id, sc)


# ---------------- 가정 체크리스트 ----------------


def _validate_assumptions(data: dict) -> str | None:
    items = data.get("assumptions")
    if not isinstance(items, list) or not items:
        return "assumptions 없음"
    if not all(isinstance(a, str) and a.strip() for a in items):
        return "빈 가정"
    return None


@router.post("/solutions/{solution_id}/assumptions/ai", response_model=ScoreOut)
async def ai_assumptions(
    solution_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    """AI가 '참이어야 하는 가정' 3~5개를 제안하고 기존 목록 뒤에 붙인다 (이미 있는 문장은 건너뜀)."""
    s = own_solution(db, user, solution_id)
    d = own_definition(db, user, s.definition_id)
    v = {"definition": definition_text(d), "hmw": d.hmw_text, "solution": s.text}
    data, _ = await generate_structured(
        db, state, user, "assumptions", "solution", s.id, v,
        f"[정의] {v['definition']}\n[HMW] {d.hmw_text}\n[해결책] {s.text}", _validate_assumptions,
    )
    if data is None:
        raise HTTPException(503, "지금은 가정을 뽑을 수 없어요. 직접 적어 볼까요?")
    sc = _get_score(db, s.id)
    current = list(sc.assumptions or [])
    have = {a["text"] for a in current}
    for a in data["assumptions"][:5]:
        a = a.strip()
        if a not in have:
            current.append({"text": a, "checked": False, "source": "ai"})
    sc.assumptions = current  # JSON 컬럼은 새 리스트를 넣어야 변경이 잡힌다
    db.commit()
    return _score_out(s.id, sc)


# ---------------- 한 문장 카드 ----------------


class DraftIn(BaseModel):
    solution_ids: list[int]


def _check_solutions(db: Session, user: User, definition_id: int, ids: list[int]) -> list[Solution]:
    sols = [own_solution(db, user, i) for i in ids]
    if any(s.definition_id != definition_id for s in sols):
        raise HTTPException(400, "이 문제의 아이디어만 고를 수 있어요")
    return sols


def _validate_card(data: dict) -> str | None:
    s = data.get("sentence")
    if not isinstance(s, str) or not s.strip():
        return "sentence 없음"
    if len(s) > 150:
        return "너무 김"
    return None


@router.post("/definitions/{definition_id}/cards/draft", response_model=CardDraft)
async def card_draft(
    definition_id: int,
    body: DraftIn,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    state: AppState = Depends(get_state),
):
    d = own_definition(db, user, definition_id)
    if not body.solution_ids:
        raise HTTPException(400, "아이디어를 하나 이상 골라 주세요")
    sols = _check_solutions(db, user, d.id, body.solution_ids)
    v = {
        "definition": definition_text(d),
        "hmw": d.hmw_text,
        "solutions": "\n".join(f"- {s.text}" for s in sols),
    }
    data, qlog = await generate_structured(
        db, state, user, "one_line_card", "definition", d.id, v,
        f"[정의] {v['definition']}\n[HMW] {d.hmw_text}\n[해결책]\n{v['solutions']}", _validate_card,
    )
    if data is None:
        raise HTTPException(503, "지금은 초안을 만들 수 없어요. 직접 적어 볼까요?")
    return CardDraft(sentence=data["sentence"].strip(), reason=data.get("reason"), draft_log_id=qlog.id)


@router.post("/definitions/{definition_id}/cards", response_model=CardOutFinal)
def card_save(
    definition_id: int, body: CardIn, db: Session = Depends(get_db), user: User = Depends(current_user)
):
    d = own_definition(db, user, definition_id)
    _check_solutions(db, user, d.id, body.solution_ids)
    sentence = body.sentence.strip()
    source = "user"
    if body.draft_log_id:
        draft = own_question(db, user, body.draft_log_id).raw_output or {}
        source = "ai" if draft.get("sentence", "").strip() == sentence else "edited"
    version = (
        db.scalar(select(func.max(OneLineCard.version)).where(OneLineCard.definition_id == d.id)) or 0
    ) + 1
    card = OneLineCard(
        user_id=user.id,
        definition_id=d.id,
        sentence=sentence,
        solution_ids=body.solution_ids,
        style=body.style,
        version=version,
        source=source,
    )
    db.add(card)
    db.commit()
    return card


@router.get("/definitions/{definition_id}/cards", response_model=list[CardOutFinal])
def card_versions(definition_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    own_definition(db, user, definition_id)
    return db.scalars(
        select(OneLineCard).where(OneLineCard.definition_id == definition_id).order_by(OneLineCard.version.desc())
    ).all()


@router.get("/one-line-cards", response_model=list[CardOutFinal])
def my_cards(db: Session = Depends(get_db), user: User = Depends(current_user)):
    """정원: 문제 정의마다 최신 카드 하나씩."""
    allc = db.scalars(
        select(OneLineCard)
        .where(OneLineCard.user_id == user.id)
        .order_by(OneLineCard.definition_id, OneLineCard.version.desc())
    ).all()
    latest: dict[int, OneLineCard] = {}
    for c in allc:
        latest.setdefault(c.definition_id, c)
    return sorted(latest.values(), key=lambda c: -c.id)
