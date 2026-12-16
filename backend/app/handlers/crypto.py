"""Crypto futures on Mudrex: connect, backtest, and the 24/7 bot (start needs a previewed confirmation)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends

from ..dependencies import get_crypto_service, get_repositories
from ..services.crypto import CryptoService

router = APIRouter(prefix="/api/crypto", tags=["crypto"])


@router.get("", summary="Connection, bot state, latest signals, activity and the Mudrex account (balance, positions)")
def status(bot: str | None = None, repos=Depends(get_repositories)) -> dict[str, Any]:
    return CryptoService(repos, bot).status()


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


@router.post("/coins/check", summary="Pasted coins {text: 'BTC, ETH, …'} → those Mudrex trades (USDT perpetuals) and those skipped")
def check_coins(body: dict[str, Any] = Body(...), svc: CryptoService = Depends(get_crypto_service)) -> dict[str, Any]:
    return svc.check_coins(str(body.get("text") or ""))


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
    return svc.stop(bool(body.get("close_all")), body.get("bot"))


# ------------------------------------------------------------ by hand (paper or live, the app's mode)
def _manual(repos=Depends(get_repositories)):
    from ..services.crypto import CryptoManualService

    return CryptoManualService(repos)


@router.get("/manual", summary="Positions for trading by hand, with live price and P&L (paper or live, the app's mode)")
def manual_positions(svc=Depends(_manual)) -> dict[str, Any]:
    return svc.positions()


@router.post("/manual/preview", summary="Check a by-hand order {symbol, side LONG|SHORT, margin ₹, leverage, stop_loss_pct}; returns a confirm token")
def manual_preview(body: dict[str, Any] = Body(...), svc=Depends(_manual)) -> dict[str, Any]:
    return svc.preview(body)


@router.post("/manual/place", summary="Place the previewed order (needs the confirm token)")
def manual_place(body: dict[str, Any] = Body(...), svc=Depends(_manual)) -> dict[str, Any]:
    return svc.place(str(body.get("confirm_token") or ""))


@router.post("/manual/close/preview", summary="Check closing a position {symbol}; returns a confirm token")
def manual_close_preview(body: dict[str, Any] = Body(...), svc=Depends(_manual)) -> dict[str, Any]:
    return svc.preview_close(str(body.get("symbol") or ""))


@router.post("/manual/close", summary="Close the previewed position (needs the confirm token)")
def manual_close(body: dict[str, Any] = Body(...), svc=Depends(_manual)) -> dict[str, Any]:
    return svc.close(str(body.get("confirm_token") or ""))


@router.post("/manual/paper/reset", summary="Reset the paper crypto account to ₹1,00,000 (paper mode only)")
def manual_paper_reset(svc=Depends(_manual)) -> dict[str, Any]:
    return svc.reset_paper()


@router.get("/dca", summary="DCA plan (tracked, nothing is sent to Mudrex): settings, holdings at live prices, buy history, next buy")
def dca_status(repos=Depends(get_repositories)) -> dict[str, Any]:
    from crypto.dca import Dca

    return Dca(repos).status()


@router.post("/dca/config", summary="Change the DCA plan {enabled, symbols, amount_inr, frequency, weekday, hour, max_total_inr}")
def dca_config(body: dict[str, Any] = Body(...), repos=Depends(get_repositories)) -> dict[str, Any]:
    from crypto.dca import Dca
    from ..errors import Unprocessable

    try:
        return Dca(repos).configure(body)
    except ValueError as exc:
        raise Unprocessable(str(exc))


@router.post("/dca/run", summary="Record this round of DCA buys now (outside the schedule)")
def dca_run(repos=Depends(get_repositories)) -> dict[str, Any]:
    from crypto.dca import Dca

    return Dca(repos).run_now()


@router.post("/dca/reset", summary="Forget the recorded DCA buys")
def dca_reset(repos=Depends(get_repositories)) -> dict[str, Any]:
    from crypto.dca import Dca

    return Dca(repos).reset()


@router.post("/dca/backtest", summary="What the DCA plan would have done {symbols, days, amount_inr, frequency, weekday, hour}, vs one lump sum on day one")
def dca_backtest(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from crypto.dca import backtest, clean
    from ..errors import Unprocessable

    try:
        c = clean({k: body.get(k) for k in ("symbols", "amount_inr", "frequency", "weekday", "hour")})
        days = int(body.get("days") or 365)
        if not 30 <= days <= 1095:
            raise ValueError("days must be 30 to 1095")
        return backtest(c["symbols"], days, c["amount_inr"], c["frequency"], c["weekday"], c["hour"])
    except ValueError as exc:
        raise Unprocessable(str(exc))
    except Exception as exc:
        raise Unprocessable(f"Mudrex candles unavailable: {exc.__class__.__name__}: {exc}")
