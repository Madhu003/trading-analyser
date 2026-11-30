"""
Errors services raise; app.main turns each into an HTTP response {"detail": "..."}.
Services never import FastAPI — they raise these instead.
"""
from __future__ import annotations


class AppError(Exception):
    status_code = 500

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


class BadRequest(AppError):
    status_code = 400


class Unauthorized(AppError):
    status_code = 401


class Forbidden(AppError):
    status_code = 403


class SignInRequired(AppError):
    """App sign-in (Firebase) missing / invalid / not allowed — the UI shows the login page."""

    status_code = 401
    auth_required = True


class NotAllowed(SignInRequired):
    status_code = 403


class NotFound(AppError):
    status_code = 404


class Conflict(AppError):
    status_code = 409


class Unprocessable(AppError):
    status_code = 422


class UpstreamError(AppError):
    """Upstox returned an error."""
    status_code = 502


class Unavailable(AppError):
    status_code = 503
