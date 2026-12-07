"""
Sign-in: every API call (except /api/health and the Upstox redirect) needs a Firebase ID token.

The React app signs in with Firebase Authentication (Google, or e-mail + password) and sends
`Authorization: Bearer <Firebase ID token>`. The backend verifies the token itself, using Google's
public signing certificates, and then checks:
  • the token is for this Firebase project (FIREBASE_PROJECT_ID) and not expired
  • the sign-in was made with Google or e-mail + password; any other method (anonymous, phone …) is refused
  • the e-mail is verified (Google accounts always are; a password account only after its verification link
    was clicked — otherwise anyone could create a password account with your address)
  • the e-mail is in AUTH_ALLOWED_EMAILS — anyone can create a Firebase account, but only the
    addresses listed there can use this app (it places real orders)
  • the sign-in itself is recent: older than AUTH_MAX_SESSION_DAYS (default 30) -> sign in again, so a stolen
    session can't be used for long (Firebase keeps a session forever on its own)
Missing configuration fails closed: no FIREBASE_PROJECT_ID / AUTH_ALLOWED_EMAILS -> every call is refused.
"""
from __future__ import annotations

import logging
import os
import re
import time
from dataclasses import dataclass
from threading import Lock

import requests
from fastapi import Request

from screener.constants import LOGGER_NAME, Env

from .errors import NotAllowed, SignInRequired

log = logging.getLogger(LOGGER_NAME)

CERTS_URL = "https://www.googleapis.com/robot/v1/metadata/x509/securetoken@system.gserviceaccount.com"
ISSUER = "https://securetoken.google.com/{project}"
GOOGLE_PROVIDER = "google.com"
PASSWORD_PROVIDER = "password"
ALLOWED_PROVIDERS = (GOOGLE_PROVIDER, PASSWORD_PROVIDER)


@dataclass(frozen=True)
class User:
    uid: str
    email: str
    name: str | None
    provider: str | None


class FirebaseVerifier:
    """Verifies Firebase ID tokens; Google's certificates are cached for as long as they allow."""

    _certs: dict[str, str] = {}
    _certs_until = 0.0
    _lock = Lock()

    def __init__(self, project_id: str, allowed_emails: set[str], max_session_days: float = 30):
        self.project_id = project_id
        self.allowed = allowed_emails
        self.max_session_s = max_session_days * 86400

    @classmethod
    def from_env(cls) -> "FirebaseVerifier":
        emails = {e.strip().lower() for e in os.getenv(Env.AUTH_ALLOWED_EMAILS, "").split(",") if e.strip()}
        try:
            days = float(os.getenv(Env.AUTH_MAX_SESSION_DAYS, "") or 30)
        except ValueError:
            days = 30
        return cls(os.getenv(Env.FIREBASE_PROJECT_ID, "").strip(), emails, min(max(days, 0.01), 90))

    @classmethod
    def certs(cls) -> dict[str, str]:
        with cls._lock:
            if time.time() >= cls._certs_until:
                r = requests.get(CERTS_URL, timeout=10)
                r.raise_for_status()
                m = re.search(r"max-age=(\d+)", r.headers.get("cache-control", ""))
                cls._certs, cls._certs_until = r.json(), time.time() + (int(m.group(1)) if m else 3600)
            return cls._certs

    def verify(self, token: str) -> User:
        from google.auth import jwt

        if not self.project_id or not self.allowed:
            raise SignInRequired(f"Sign-in isn't configured on the server: set {Env.FIREBASE_PROJECT_ID} and "
                               f"{Env.AUTH_ALLOWED_EMAILS} in backend/.env")
        try:
            claims = jwt.decode(token, certs=self.certs(), audience=self.project_id, clock_skew_in_seconds=10)
        except Exception as exc:
            raise SignInRequired(f"Sign-in expired or invalid — sign in again ({exc.__class__.__name__})")
        if claims.get("iss") != ISSUER.format(project=self.project_id) or not claims.get("sub"):
            raise SignInRequired("Sign-in token is not from this app's Firebase project")
        if time.time() - float(claims.get("auth_time") or 0) > self.max_session_s:
            raise SignInRequired("For safety you sign in again every few weeks — sign in again")
        email = str(claims.get("email") or "").lower()
        provider = (claims.get("firebase") or {}).get("sign_in_provider")
        if provider not in ALLOWED_PROVIDERS:
            raise NotAllowed("Sign in with Google or with your e-mail and password")
        if not claims.get("email_verified"):
            raise NotAllowed("Verify your e-mail first — open the link Firebase sent you, then sign in again")
        if email not in self.allowed:
            log.warning("[auth] refused signed-in user %s (not in %s)", claims.get("sub"), Env.AUTH_ALLOWED_EMAILS)
            raise NotAllowed("This account isn't allowed to use this app")
        return User(uid=claims["sub"], email=email, name=claims.get("name"), provider=provider)


def require_user(request: Request) -> User:
    """FastAPI dependency: the signed-in, allowed user (or 401 / 403)."""
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        raise SignInRequired("Sign in first")
    user = FirebaseVerifier.from_env().verify(header[7:].strip())
    request.state.user = user
    return user
