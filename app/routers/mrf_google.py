"""MRF portal Google sign-in (docs/API_CONTRACT.md, MRF Portal Google Sign-in)."""
import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import MrfSession, MrfUser
from app.mrf_lists import ALLOWED_EMAIL_DOMAINS, DEPARTMENTS, POSITIONS
from app.schemas import MrfSignupRequest
from app.routers.mrf import MRF_SESSION_COOKIE_NAME, MRF_SESSION_DURATION_SECONDS, MRF_STATUS_APPROVED, check_and_record_signup_attempt

router = APIRouter()
logger = logging.getLogger(__name__)

CLIENT_ID = os.environ["GOOGLE_OAUTH_CLIENT_ID"]
CLIENT_SECRET = os.environ["GOOGLE_OAUTH_CLIENT_SECRET"]
REDIRECT_URI = os.environ["GOOGLE_OAUTH_REDIRECT_URI"]
SECRET_KEY = os.environ["SECRET_KEY"].encode()

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
ISSUERS = ("https://accounts.google.com", "accounts.google.com")
HTTP_TIMEOUT_SECONDS = 10

STATE_COOKIE = "mrf_oauth_state"
STATE_COOKIE_PATH = "/api/v1/mrf/google"
PENDING_COOKIE = "mrf_google_pending"
SHORT_COOKIE_SECONDS = 600
NAME_MAX_CHARS = 100

FAIL_LIMIT = 10
FAIL_WINDOW_SECONDS = 60
FAILS: Dict[str, List[float]] = {}


def sign(purpose: str, data: dict) -> str:
    body = base64.urlsafe_b64encode(json.dumps({**data, "exp": int(time.time()) + SHORT_COOKIE_SECONDS}).encode()).decode()
    mac = hmac.new(SECRET_KEY, f"{purpose}.{body}".encode(), hashlib.sha256).hexdigest()
    return f"{body}.{mac}"


def unsign(purpose: str, value: Optional[str]) -> Optional[dict]:
    try:
        body, mac = value.split(".")
        expected = hmac.new(SECRET_KEY, f"{purpose}.{body}".encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(mac.encode(), expected.encode()):
            return None
        data = json.loads(base64.urlsafe_b64decode(body))
        return data if data["exp"] > time.time() else None
    except (AttributeError, ValueError, KeyError, TypeError):
        return None


def set_short_cookie(response, key: str, value: str, path: str):
    response.set_cookie(key=key, value=value, max_age=SHORT_COOKIE_SECONDS, path=path,
                        httponly=True, secure=True, samesite="lax")


def redirect(url: str) -> RedirectResponse:
    response = RedirectResponse(url=url, status_code=302, headers={"Cache-Control": "no-store"})
    response.delete_cookie(STATE_COOKIE, path=STATE_COOKIE_PATH, httponly=True, secure=True, samesite="lax")
    return response


def fail(client_ip: str, reason: str, error: str = "google_failed") -> RedirectResponse:
    FAILS.setdefault(client_ip, []).append(time.time())
    logger.warning("MRF Google sign-in refused: %s", reason)
    return redirect(f"/mrf/login?error={error}")


@router.get("/google/start")
async def google_start():
    state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    query = urlencode({"client_id": CLIENT_ID, "redirect_uri": REDIRECT_URI, "response_type": "code",
                       "scope": "openid email profile", "state": state, "nonce": nonce,
                       "prompt": "select_account"})
    response = RedirectResponse(url=f"{AUTH_URL}?{query}", status_code=302, headers={"Cache-Control": "no-store"})
    set_short_cookie(response, STATE_COOKIE, sign("state", {"state": state, "nonce": nonce}), STATE_COOKIE_PATH)
    return response


@router.get("/google/callback")
async def google_callback(request: Request, code: str = "", state: str = "", error: str = "",
                          db: AsyncSession = Depends(get_db)):
    ip = request.client.host if request.client else "unknown"
    now_ts = time.time()
    recent = [t for t in FAILS.get(ip, []) if now_ts - t < FAIL_WINDOW_SECONDS]
    FAILS[ip] = recent
    if len(recent) >= FAIL_LIMIT:
        raise HTTPException(status_code=429, detail="Too many sign-in attempts. Please try again later.")

    saved = unsign("state", request.cookies.get(STATE_COOKIE))
    if not saved or not hmac.compare_digest(saved["state"].encode(), state.encode()):
        return fail(ip, "state mismatch")
    if error or not code:
        return fail(ip, "no code from Google")

    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS) as client:
            token = await client.post(TOKEN_URL, data={
                "code": code, "client_id": CLIENT_ID, "client_secret": CLIENT_SECRET,
                "redirect_uri": REDIRECT_URI, "grant_type": "authorization_code"})
        token.raise_for_status()
        # The ID token comes straight from Google over TLS, so its claims are checked without a signature check.
        payload = token.json()["id_token"].split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (httpx.HTTPError, ValueError, KeyError, IndexError):
        return fail(ip, "token exchange failed")

    if (claims.get("iss") not in ISSUERS or claims.get("aud") != CLIENT_ID
            or claims.get("exp", 0) <= time.time() or claims.get("nonce") != saved["nonce"]):
        return fail(ip, "ID token claims invalid")

    sub = claims.get("sub")
    email = str(claims.get("email", "")).strip().lower()
    if not sub or not email or claims.get("email_verified") not in (True, "true"):
        return fail(ip, "email not verified")
    if email.rpartition("@")[2] not in ALLOWED_EMAIL_DOMAINS:
        return fail(ip, "domain not allowed", "domain_not_allowed")

    user = (await db.execute(select(MrfUser).where(MrfUser.google_sub == sub))).scalar_one_or_none()
    if user is None:
        user = (await db.execute(select(MrfUser).where(MrfUser.email == email))).scalar_one_or_none()
        if user is not None:
            if user.google_sub and user.google_sub != sub:
                return fail(ip, "email linked to another Google account")
            user.google_sub = sub
            try:
                await db.commit()
            except IntegrityError:
                await db.rollback()
                return fail(ip, "account link conflict")
            await db.refresh(user)

    if user is None:
        response = redirect("/mrf/signup")
        set_short_cookie(response, PENDING_COOKIE, sign("pending", {
            "sub": sub, "email": email,
            "first_name": str(claims.get("given_name", ""))[:NAME_MAX_CHARS],
            "last_name": str(claims.get("family_name", ""))[:NAME_MAX_CHARS]}), "/")
        return response

    if user.status != MRF_STATUS_APPROVED:
        return redirect("/mrf/login?notice=pending")

    now = datetime.now(timezone.utc)
    session_id = secrets.token_urlsafe(32)
    db.add(MrfSession(id=session_id, user_id=user.id, created_at=now, last_active_at=now,
                      expires_at=now + timedelta(seconds=MRF_SESSION_DURATION_SECONDS)))
    await db.commit()
    response = redirect("/mrf/requests")
    response.set_cookie(key=MRF_SESSION_COOKIE_NAME, value=session_id, max_age=MRF_SESSION_DURATION_SECONDS,
                        path="/", httponly=True, secure=True, samesite="lax")
    return response


@router.post("/signup", status_code=201)
async def google_signup(payload: MrfSignupRequest, request: Request, db: AsyncSession = Depends(get_db)):
    check_and_record_signup_attempt(request.client.host if request.client else "unknown")
    pending = unsign("pending", request.cookies.get(PENDING_COOKIE))
    if not pending:
        raise HTTPException(status_code=401, detail="Your sign-in expired. Please sign in with Google again.")

    first_name, last_name = payload.first_name.strip(), payload.last_name.strip()
    if not first_name or not last_name:
        raise HTTPException(status_code=422, detail="first_name and last_name must not be empty")
    if len(first_name) > NAME_MAX_CHARS or len(last_name) > NAME_MAX_CHARS:
        raise HTTPException(status_code=422, detail="first_name and last_name must be at most 100 characters")
    if payload.department not in DEPARTMENTS:
        raise HTTPException(status_code=422, detail="department is not allowed")
    if payload.position not in POSITIONS:
        raise HTTPException(status_code=422, detail="position is not allowed")

    db.add(MrfUser(first_name=first_name, last_name=last_name, email=pending["email"],
                   google_sub=pending["sub"], department=payload.department, position=payload.position))
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Email already registered")

    response = Response(status_code=201, headers={"Cache-Control": "no-store"})
    response.delete_cookie(PENDING_COOKIE, path="/", httponly=True, secure=True, samesite="lax")
    return response
