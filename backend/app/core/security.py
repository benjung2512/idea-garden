"""베타용 간단 로그인 토큰: "<user_id>.<HMAC 서명>". 정식 출시 전에 교체한다."""
import hashlib
import hmac

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.models import User


def _sign(user_id: int) -> str:
    key = get_settings().secret_key.encode()
    return hmac.new(key, str(user_id).encode(), hashlib.sha256).hexdigest()[:32]


def make_token(user_id: int) -> str:
    return f"{user_id}.{_sign(user_id)}"


def parse_token(token: str) -> int | None:
    try:
        uid_s, sig = token.split(".", 1)
        uid = int(uid_s)
    except ValueError:
        return None
    return uid if hmac.compare_digest(sig, _sign(uid)) else None


def current_user(
    authorization: str = Header(default=""), db: Session = Depends(get_db)
) -> User:
    token = authorization.removeprefix("Bearer ").strip()
    uid = parse_token(token) if token else None
    user = db.get(User, uid) if uid else None
    if user is None:
        raise HTTPException(status_code=401, detail="로그인이 필요해요")
    return user
