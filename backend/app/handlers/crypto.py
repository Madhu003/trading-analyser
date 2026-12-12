"""Crypto futures on Mudrex: connect, backtest, and the 24/7 bot (start needs a previewed confirmation)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends

from ..dependencies import get_crypto_service
from ..services.crypto import CryptoService

router = APIRouter(prefix="/api/crypto", tags=["crypto"])


@router.get("", summary="Connection, bot state, latest signals, activity and the Mudrex account (balance, positions)")
def status(svc: CryptoService = Depends(get_crypto_service)) -> dict[str, Any]:
    return svc.status()


@router.get("/connection", summary="Is Mudrex connected (masked secret)? check=true also asks Mudrex (secret valid, balance)")
def connection(check: bool = False, svc: CryptoService = Depends(get_crypto_service)) -> dict[str, Any]:
    return svc.connection(check)


@router.post("/connect", summary="Save the Mudrex API secret (checked against Mudrex, stored encrypted, never returned)")
def connect(body: dict[str, Any] = Body(...), svc: CryptoService = Depends(get_crypto_service)) -> dict[str, Any]:
    return svc.connect(str(body.get("api_secret") or ""))


@router.delete("/connect", summary="Forget the saved Mudrex API secret")
def disconnect(svc: CryptoService = Depends(get_crypto_service)) -> dict[str, Any]:
    return svc.disconnect()


@router.post("/transfer", summary="Move INR between your Mudrex Spot and Futures wallets: {amount, direction: to_futures | to_spot}")
def transfer(body: dict[str, Any] = Body(...), svc: CryptoService = Depends(get_crypto_service)) -> dict[str, Any]:
    return svc.transfer(body.get("amount"), str(body.get("direction") or ""))


@router.post("/backtest", summary="Backtest the 9/21 EMA + 200 EMA rules on Mudrex candles (public data)")
def backtest(body: dict[str, Any] = Body(default_factory=dict), svc: CryptoService = Depends(get_crypto_service)) -> dict[str, Any]:
    return svc.backtest(body)


@router.post("/bot/preview", summary="Check a bot setup and get a one-time confirm token (nothing starts yet)")
def preview(body: dict[str, Any] = Body(default_factory=dict), svc: CryptoService = Depends(get_crypto_service)) -> dict[str, Any]:
    return svc.preview(body)


@router.post("/bot/start", summary="Start the previewed bot (needs the confirm token) — it then trades 24/7 by itself")
def start(body: dict[str, Any] = Body(...), svc: CryptoService = Depends(get_crypto_service)) -> dict[str, Any]:
    return svc.start(str(body.get("confirm_token") or ""))


@router.post("/bot/stop", summary="Stop the bot; body {close_all: true} also closes every position it trades")
def stop(body: dict[str, Any] = Body(default_factory=dict), svc: CryptoService = Depends(get_crypto_service)) -> dict[str, Any]:
    return svc.stop(bool(body.get("close_all")))
