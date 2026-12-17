"""
FastAPI application factory.

    uvicorn api:app --reload --port 8000      (docs at http://localhost:8000/docs)

Layers:  handlers (routes)  ->  services (business logic)  ->  repositories (SQL, screener/repositories)
"""
from __future__ import annotations

import logging
import os

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from screener.constants import APP_NAME, APP_VERSION, LOG_DATE_FORMAT, LOG_FORMAT, LOGGER_NAME, Env

from .dependencies import get_config
from .errors import AppError
from .auth import require_user
from .handlers import PUBLIC_ROUTERS, ROUTERS
from .services.autopilot import AutoPilotScheduler
from .services.crypto import CryptoScheduler
from .services.us import UsScheduler
from .services.push import ReminderScheduler


def create_app() -> FastAPI:
    config = get_config()
    logging.basicConfig(level=config.log_level, format=LOG_FORMAT, datefmt=LOG_DATE_FORMAT)
    if os.getenv(Env.UPSTOX_ACCESS_TOKEN):
        logging.getLogger(LOGGER_NAME).info(
            "%s from .env is used when there is no token from Connect Upstox", Env.UPSTOX_ACCESS_TOKEN)

    app = FastAPI(title=APP_NAME, version=APP_VERSION)
    app.add_middleware(CORSMiddleware, allow_origins=list(config.cors_origins), allow_methods=["*"], allow_headers=["*"])

    @app.exception_handler(AppError)
    async def app_error(_: Request, exc: AppError):
        content = {"detail": exc.detail}
        if getattr(exc, "auth_required", False):
            content["auth_required"] = True   # the UI goes back to the sign-in page
        return JSONResponse(status_code=exc.status_code, content=content)

    for router in PUBLIC_ROUTERS:          # /api/health, the Upstox redirect
        app.include_router(router)
    for router in ROUTERS:                 # everything else: signed-in, allowed users only
        app.include_router(router, dependencies=[Depends(require_user)])

    @app.on_event("startup")
    def start_reminders():                 # PUSH_REMINDERS=on only on the server that should send them
        AutoPilotScheduler.start(config)   # armed day plans (AUTOPILOT=off disables it)
        CryptoScheduler.start(config)      # the 24/7 Mudrex bot while started (CRYPTO_BOT=off disables it)
        UsScheduler.start(config)          # the US systems while started (US_BOT=off disables it)
        if config.push_reminders and config.push_configured:
            ReminderScheduler.start(config)
        elif config.push_reminders:
            logging.getLogger(LOGGER_NAME).warning("PUSH_REMINDERS is on but VAPID keys are missing — run "
                                                   "`python main.py vapid`")
    return app


app = create_app()
