import hashlib
import hmac
import secrets
from datetime import timedelta

from fastapi import Cookie, Depends, HTTPException, Response
from sqlalchemy import delete
from sqlalchemy.orm import Session

from .db import Login, SessionLocal, User, now
from .settings import settings

COOKIE = "vivaroom_login"
LIFETIME = timedelta(days=14)


def _scrypt(password: str, salt: bytes) -> str:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1).hex()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}:{_scrypt(password, salt)}"


def check_password(password: str, stored: str) -> bool:
    salt, digest = stored.split(":")
    return hmac.compare_digest(_scrypt(password, bytes.fromhex(salt)), digest)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def get_db():
    with SessionLocal() as db:
        yield db


def start_login(db: Session, user: User, response: Response) -> None:
    token = secrets.token_urlsafe(32)
    db.execute(delete(Login).where(Login.expires < now()))
    db.add(Login(token_hash=_digest(token), user_id=user.id, expires=now() + LIFETIME))
    db.commit()
    response.set_cookie(
        COOKIE, token, max_age=int(LIFETIME.total_seconds()),
        httponly=True, samesite="lax", secure=settings.secure_cookies,
    )


def end_login(db: Session, token: str | None, response: Response) -> None:
    if token:
        db.execute(delete(Login).where(Login.token_hash == _digest(token)))
        db.commit()
    response.delete_cookie(COOKIE)


def current_user(
    db: Session = Depends(get_db), token: str | None = Cookie(default=None, alias=COOKIE)
) -> User:
    login = db.get(Login, _digest(token)) if token else None
    if not login or login.expires < now():
        raise HTTPException(401, "Please sign in.")
    return db.get(User, login.user_id)
