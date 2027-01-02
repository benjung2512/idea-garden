"""결론을 정한 뒤: 시험은 원할 때만 한다. 틀리면 크게 잃거나 되돌리기 어려울 때만 까닭 한 줄과 함께 권한다 (2027-01-02 사용자 결정)."""
import asyncio
import logging

from sqlalchemy.orm import Session

from app.deps import AppState
from app.models import User
from app.services.mindmap.keywords import hide_private
from app.services.questions import generate_structured

log = logging.getLogger("trial")
NONE = {"why": "", "tries": []}


def read(data: dict) -> dict:
    """화면에 줄 모양. 까닭을 대지 못하면 권하지 않는다."""
    line = lambda v, most: " ".join(v.split())[:most] if isinstance(v, str) else ""  # noqa: E731
    tries = [t for t in (line(t, 200) for t in data.get("tries") or []) if t]
    return {"why": line(data.get("why"), 120) if data.get("risky") is True else "", "tries": list(dict.fromkeys(tries))[:3]}


async def advise(
    db: Session, state: AppState, user: User, target: tuple[str, int], *, topic: str, conclusion: str, notes: str = "", private: bool, tier: str | None = None,
) -> dict:
    """{why: 권하는 까닭(권하지 않으면 빈 글), tries: 작게 해 볼 일}. 도움말일 뿐이라 안 되면 조용히 빈 것을 준다."""
    if private and state.llm.credit()[2] == "out":
        return NONE
    try:
        data, _ = await asyncio.wait_for(
            generate_structured(
                db, state, user, "trial", *target,
                {"topic": hide_private(topic), "conclusion": hide_private(conclusion), "notes": hide_private(notes) or "(없음)"},
                "결론 하나", lambda d: None if read(d)["tries"] else "해 볼 일이 없음",
                tier=tier, keep_output=not private,
            ),
            timeout=state.settings.meeting_options_wait_sec,
        )
    except Exception as e:  # noqa: BLE001  시간 초과 등
        log.warning("시험 권하기 실패: %s", type(e).__name__)
        db.rollback()
        return NONE
    return read(data) if data else NONE
