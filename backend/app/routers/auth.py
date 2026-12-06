from urllib.parse import urlencode
import logging

from authlib.integrations.base_client.errors import OAuthError
from authlib.integrations.starlette_client import OAuth
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
import httpx
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models, schemas
from app.auth import (
    AuthContext,
    auth_session_response,
    create_session,
    establish_registered_session,
    google_auth_configured,
    get_current_identity,
    hash_password,
    normalize_email,
    set_session_cookie,
    verify_csrf_dependency,
    verify_password,
)
from app.config import settings
from app.database import get_db

router = APIRouter(prefix="/auth", tags=["authentication"])
logger = logging.getLogger(__name__)


def _google_client():
    if not google_auth_configured():
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Google sign-in is not configured",
        )

    oauth = OAuth()
    oauth.register(
        name="google",
        client_id=settings.google_client_id,
        client_secret=settings.google_client_secret,
        server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
        client_kwargs={
            "scope": "openid email profile",
            "code_challenge_method": "S256",
        },
    )
    return oauth.create_client("google")


@router.get("/session", response_model=schemas.AuthSessionRead)
def get_session(identity: AuthContext = Depends(get_current_identity)):
    return auth_session_response(identity)


@router.post(
    "/register",
    response_model=schemas.AuthSessionRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(verify_csrf_dependency)],
)
def register(
    payload: schemas.AuthCredentials,
    response: Response,
    identity: AuthContext = Depends(get_current_identity),
    db: Session = Depends(get_db),
):
    if identity.user.account_type != "anonymous":
        raise HTTPException(status.HTTP_409_CONFLICT, "An account is already signed in")

    email = normalize_email(str(payload.email))
    if db.scalar(select(models.User.id).where(models.User.email == email)) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")

    user = models.User(
        account_type="registered",
        email=email,
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "An account with this email already exists"
        ) from exc
    return establish_registered_session(db, response, identity, user)


@router.post(
    "/login",
    response_model=schemas.AuthSessionRead,
    dependencies=[Depends(verify_csrf_dependency)],
)
def login(
    payload: schemas.AuthCredentials,
    response: Response,
    identity: AuthContext = Depends(get_current_identity),
    db: Session = Depends(get_db),
):
    user = db.scalar(
        select(models.User).where(
            models.User.email == normalize_email(str(payload.email)),
            models.User.account_type == "registered",
        )
    )
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    return establish_registered_session(db, response, identity, user)


@router.post(
    "/logout",
    response_model=schemas.AuthSessionRead,
    dependencies=[Depends(verify_csrf_dependency)],
)
def logout(
    response: Response,
    identity: AuthContext = Depends(get_current_identity),
    db: Session = Depends(get_db),
):
    db.delete(identity.session)
    guest = models.User(account_type="anonymous")
    db.add(guest)
    db.flush()
    guest_session, token = create_session(guest)
    db.add(guest_session)
    db.commit()
    db.refresh(guest)
    db.refresh(guest_session)
    set_session_cookie(response, token, guest_session.expires_at)
    return auth_session_response(
        AuthContext(user=guest, session=guest_session, raw_token=token)
    )

@router.get("/google/login")
async def google_login(
    request: Request,
    identity: AuthContext = Depends(get_current_identity),
):
    google = _google_client()
    try:
        redirect = await google.authorize_redirect(request, settings.google_redirect_uri)
    except httpx.HTTPError as exc:
        logger.warning("Google authorization endpoint could not be reached: %s", exc)
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, "Google sign-in is temporarily unavailable"
        ) from exc
    set_session_cookie(redirect, identity.raw_token, identity.session.expires_at)
    return redirect


@router.get("/google/callback")
async def google_callback(
    request: Request,
    identity: AuthContext = Depends(get_current_identity),
    db: Session = Depends(get_db),
):
    google = _google_client()
    try:
        token = await google.authorize_access_token(request)
    except OAuthError as exc:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Google sign-in could not be completed"
        ) from exc
    except httpx.HTTPError as exc:
        logger.warning("Google token exchange failed: %s", exc)
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, "Google sign-in is temporarily unavailable"
        ) from exc

    claims = token.get("userinfo")
    if not isinstance(claims, dict):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Google did not return verified account details"
        )
    email = claims.get("email")
    subject = claims.get("sub")
    if (
        not isinstance(email, str)
        or claims.get("email_verified") is not True
        or not isinstance(subject, str)
        or not subject
    ):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Google did not return a verified email"
        )

    email = normalize_email(email)
    external_identity = db.scalar(
        select(models.OAuthIdentity).where(
            models.OAuthIdentity.provider == "google",
            models.OAuthIdentity.subject == subject,
        )
    )
    user = (
        db.get(models.User, external_identity.user_id)
        if external_identity is not None
        else None
    )
    if user is None:
        user = db.scalar(select(models.User).where(models.User.email == email))
        if user is None:
            user = models.User(account_type="registered", email=email)
            db.add(user)
            db.flush()

        existing_provider_identity = db.scalar(
            select(models.OAuthIdentity).where(
                models.OAuthIdentity.user_id == user.id,
                models.OAuthIdentity.provider == "google",
            )
        )
        if existing_provider_identity is not None:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "A different Google account is already linked to this email",
            )
        db.add(
            models.OAuthIdentity(
                user_id=user.id,
                provider="google",
                subject=subject,
            )
        )
        db.flush()

    frontend_url = settings.frontend_base_url.rstrip("/") + "/"
    redirect = RedirectResponse(frontend_url + "?" + urlencode({"auth": "success"}))
    establish_registered_session(db, redirect, identity, user)
    return redirect
