from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets

from fastapi import Depends, HTTPException, Request, Response, status
from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models
from app.config import settings
from app.database import get_db

SESSION_COOKIE_NAME = "recipe_session"
_password_hasher = PasswordHash.recommended()


@dataclass(frozen=True)
class AuthContext:
    user: models.User
    session: models.UserSession
    raw_token: str


def normalize_email(email: str) -> str:
    return email.strip().casefold()


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    if password_hash is None:
        return False
    return _password_hasher.verify(password, password_hash)


def google_auth_configured() -> bool:
    return bool(
        settings.google_client_id
        and settings.google_client_secret
        and settings.oauth_state_secret
    )


def _token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def set_session_cookie(response: Response, token: str, expires_at: datetime) -> None:
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    max_age = max(0, int((expires_at - datetime.now(timezone.utc)).total_seconds()))
    response.set_cookie(
        SESSION_COOKIE_NAME,
        token,
        max_age=max_age,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",
        path="/",
    )


def create_session(user: models.User) -> tuple[models.UserSession, str]:
    token = secrets.token_urlsafe(32)
    session = models.UserSession(
        user=user,
        token_hash=_token_digest(token),
        csrf_token=secrets.token_urlsafe(32),
        expires_at=datetime.now(timezone.utc)
        + timedelta(seconds=settings.session_ttl_seconds),
    )
    return session, token


def get_current_identity(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthContext:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if token:
        session = db.scalar(
            select(models.UserSession).where(
                models.UserSession.token_hash == _token_digest(token)
            )
        )
        if session is not None:
            expires_at = session.expires_at
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            if expires_at > datetime.now(timezone.utc):
                user = db.get(models.User, session.user_id)
                if user is not None:
                    set_session_cookie(response, token, expires_at)
                    return AuthContext(user=user, session=session, raw_token=token)
            db.delete(session)
            db.commit()

    user = models.User(account_type="anonymous")
    session, token = create_session(user)
    db.add_all([user, session])
    db.commit()
    db.refresh(user)
    db.refresh(session)
    set_session_cookie(response, token, session.expires_at.replace(tzinfo=timezone.utc))
    return AuthContext(user=user, session=session, raw_token=token)


def verify_csrf_token(request: Request, identity: AuthContext) -> None:
    supplied = request.headers.get("X-CSRF-Token", "")
    if not supplied or not hmac.compare_digest(
        supplied.encode("utf-8"), identity.session.csrf_token.encode("utf-8")
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Invalid CSRF token")


def auth_session_response(
    identity: AuthContext,
) -> dict[str, str | bool | None]:
    return {
        "account_type": identity.user.account_type,
        "email": identity.user.email,
        "csrf_token": identity.session.csrf_token,
        "google_enabled": google_auth_configured(),
    }


def establish_registered_session(
    db: Session,
    response: Response,
    identity: AuthContext,
    user: models.User,
) -> dict[str, str | bool | None]:
    if identity.user.account_type == "registered" and identity.user.id != user.id:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Sign out before switching to a different account",
        )

    if identity.user.account_type == "anonymous":
        from app.services.recipes import transfer_guest_recipes

        transfer_guest_recipes(db, identity.user.id, user.id)

    db.delete(identity.session)
    new_session, new_token = create_session(user)
    db.add(new_session)
    db.commit()
    db.refresh(new_session)
    set_session_cookie(
        response, new_token, new_session.expires_at.replace(tzinfo=timezone.utc)
    )
    return {
        "account_type": user.account_type,
        "email": user.email,
        "csrf_token": new_session.csrf_token,
        "google_enabled": google_auth_configured(),
    }


def verify_csrf_dependency(
    request: Request,
    identity: AuthContext = Depends(get_current_identity),
) -> None:
    verify_csrf_token(request, identity)
