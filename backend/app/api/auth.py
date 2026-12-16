from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.common import get_state
from app.core.db import get_db
from app.core.security import current_user, make_token
from app.deps import AppState
from app.models import User
from app.schemas import LoginIn, LoginOut

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=LoginOut)
def login(body: LoginIn, db: Session = Depends(get_db), state: AppState = Depends(get_state)):
    """베타 로그인: 초대 코드 + 닉네임. 같은 코드·닉네임이면 같은 사용자로 들어간다."""
    if body.invite_code not in state.settings.invite_code_list:
        raise HTTPException(403, "초대 코드가 맞지 않아요")
    if not body.consent_ai_transfer:
        raise HTTPException(400, "입력 내용이 외부 AI로 전송되는 데 동의해야 쓸 수 있어요")
    nickname = body.nickname.strip()
    user = db.scalar(
        select(User).where(User.nickname == nickname, User.invite_code == body.invite_code)
    )
    if user is None:
        user = User(
            nickname=nickname,
            university=body.university,
            invite_code=body.invite_code,
            consent_ai_transfer=True,
            consent_training=body.consent_training,
        )
        db.add(user)
    else:
        user.consent_training = body.consent_training
    db.commit()
    return LoginOut(token=make_token(user.id), user_id=user.id, nickname=user.nickname)


@router.get("/me", response_model=LoginOut)
def me(user: User = Depends(current_user)):
    return LoginOut(token=make_token(user.id), user_id=user.id, nickname=user.nickname)
