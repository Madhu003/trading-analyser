"""Console output and JSON-safe serialisation. Everything the UI shows is also printed here."""
from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd

from .constants import CheckStatus, SizingMode, StatKind, TargetAction
from .settings import Settings

pd.set_option("display.width", 200)
pd.set_option("display.max_columns", 30)


class ResultSerializer:
    """DataFrames -> records, NaN/inf -> null, numpy scalars -> Python: safe for JSON and the database."""

    @staticmethod
    def to_jsonable(r: dict) -> dict:
        """JSON-safe copy: DataFrames -> records, NaN/inf -> null, numpy scalars -> Python."""
        def conv(v):
            if isinstance(v, (float, np.floating)):
                return float(v) if math.isfinite(v) else None
            if isinstance(v, np.integer):
                return int(v)
            if isinstance(v, pd.DataFrame):
                df = v.copy()
                for col in df.columns:
                    if pd.api.types.is_datetime64_any_dtype(df[col]):
                        df[col] = df[col].dt.strftime("%Y-%m-%d")
                return json.loads(df.to_json(orient="records"))
            if isinstance(v, dict):
                return {k: conv(x) for k, x in v.items()}
            if isinstance(v, list):
                return [conv(x) for x in v]
            return v
        return conv(r)



class LedgerFormatter:
    """Column names and summary rows exactly as in the tracking sheet."""

    @staticmethod
    def headers(settings: dict) -> dict:
        return {
            "sr": "SR", "symbol": "Stock Name", "entry_date": "Entry Date", "exit_date": "Exit Date",
            "entry_price": "Entry Price", "days_held": "Days held", "cmp": "CMP (Current Market Price)",
            "initial_sl": f"Initial SL ({settings['stop_loss_pct']:g}%)", "tsl": "TSL", "stop_loss": "StopLoss",
            "target": f"Target ({settings['target_pct']:g}%)", "exit_price": "Exit Price", "qty": "Quantity",
            "invested": "Invested Value", "charges": "Charges", "pnl": "PNL", "ret_pct": "%Ret", "remarks": "Remarks",
            "bars_held": "Bars held", "status": "Status",
        }



    @staticmethod
    def sheet_ledger(ledger: pd.DataFrame, settings: dict) -> pd.DataFrame:
        h = LedgerFormatter.headers(settings)
        keys = [k for k in h if k not in ("bars_held", "status")]
        out = ledger[keys].rename(columns=h).copy()
        out["%Ret"] = out["%Ret"].map(lambda v: f"{v:.2f}%")
        return out



    @staticmethod
    def portfolio_rows(pf: dict) -> list[tuple[str, str]]:
        return [
            ("Starting Capital", f"{pf['starting_capital']:,.2f}"),
            ("Invested Capital", f"{pf['invested_capital']:,.2f}"),
            ("Current Cash", f"{pf['current_cash']:,.2f}"),
            ("Market Value (open)", f"{pf['market_value']:,.2f}"),
            ("Portfolio Value", f"{pf['portfolio_value']:,.2f}"),
            ("NET PNL", f"{pf['net_pnl']:,.2f}"),
            ("  Realized / Unrealized", f"{pf['realized_pnl']:,.2f} / {pf['unrealized_pnl']:,.2f}"),
            ("Capital per Stock", f"{pf['capital_per_stock']:,.0f}" if pf["capital_per_stock"] else pf["sizing"]),
            ("Net %Returns (on invested)", f"{pf['net_return_pct']:.4f}%"),
            ("Return on Starting Capital", f"{pf['return_on_capital_pct']:.2f}%"),
            ("Trades (open / closed)", f"{pf['total_trades']} ({pf['open_trades']} / {pf['closed_trades']})"),
            ("TGT Hit / TSL Hit / SL Hit", f"{pf['tgt_hit']} / {pf['tsl_hit']} / {pf['sl_hit']}"),
        ]



    @staticmethod
    def fmt_stat(r: dict) -> str:
        v = r["value"]
        if v is None:
            return "—"
        return {StatKind.PCT: f"{v:,.2f}%", StatKind.MONEY: f"{v:,.2f}", StatKind.NUM: f"{v:,.2f}",
                StatKind.INT: f"{v:,}"}.get(r["kind"], str(v))




class ConsoleReport:
    """Prints settings and a full run (scan, portfolio, ledger, report, trust, equity curve)."""

    WIDTH = 100

    @staticmethod
    def banner(title: str):
        print("\n" + "═" * ConsoleReport.WIDTH + f"\n  {title}\n" + "═" * ConsoleReport.WIDTH)



    @staticmethod
    def table(df: pd.DataFrame, max_rows: int = 30):
        if df is None or df.empty:
            print("  (none)")
            return
        print(df.head(max_rows).to_string(index=False))
        if len(df) > max_rows:
            print(f"  … {len(df) - max_rows} more rows (see CSV)")



    def settings(self, s: Settings):
        self.banner("SETTINGS")
        rows = [
            ("Capital", f"₹{s.capital:,.0f}"),
            ("Sizing", f"₹{s.capital_per_stock:,.0f} per stock" if s.sizing_mode == SizingMode.FIXED_AMOUNT
                       else f"{s.risk_per_trade_pct}% of equity at risk"),
            ("Timeframe", f"{s.timeframe} — buy on a new {s.lookback_bars}-bar high ({s.signal_price})"),
            ("Trailing exit", {"ema": f"weekly/daily close below the {s.trail_ema_days}-day EMA",
                               "pct": f"{s.trail_pct}% below the highest high"}.get(
                s.trail_mode, f"lowest low of last {s.trail_bars} bars" if s.trail_bars else "off")),
            ("Market filter", "off" if s.market_filter == "off" else f"{s.market_filter} above its {s.market_ema_days}-day EMA"),
            ("Entry filters", ", ".join(x for x in [
                f"volume ≥ {s.min_volume_ratio}x" if s.min_volume_ratio else "", "stage-2 trend" if s.trend_filter else "",
                f"price ≥ ₹{s.min_price:g}" if s.min_price else "", f"turnover ≥ ₹{s.min_turnover_cr:g} Cr" if s.min_turnover_cr else "",
            ] if x) or "none"),
            ("At target", "keep holding (trailing SL only)" if s.target_action == TargetAction.HOLD else "sell (GTT OCO)"),
            ("Stop loss / Target", f"-{s.stop_loss_pct}% / +{s.target_pct}%"),
            ("Max position / slots", f"{s.max_position_pct}% / {s.max_open_positions}"),
            ("Costs", f"{s.cost_per_side_pct}% per side"),
            ("Near-high tolerance", f"{s.near_high_tolerance_pct}%"),
            ("Backtest", f"{s.backtest_start} → {s.end_date}"),
            ("Data source", s.data_source + (" (Upstox token ✓)" if s.has_upstox_token else " (no Upstox token)")),
            ("Universe", ", ".join(s.symbols) if s.symbols else "NIFTY 100"),
        ]
        for k, v in rows:
            print(f"  {k:<28} {v}")



    def result(self, r: dict):
        sig = r["signals"]
        self.banner(f"BUY CANDIDATES — hit a new 52-week high on {r['market_date']}  ({len(sig)} stocks, data: {r['data_source']})")
        if not sig.empty:
            cols = ["symbol", "price", "day_high", "prior_52w_high", "hits_last_5_days",
                    "qty", "investment", "initial_sl", "tsl", "stop_loss", "target", "max_loss", "potential_gain"]
            self.table(sig[cols], 100)
        else:
            print("  No NIFTY 100 stock is at its 52-week high right now.")

        bt = r["backtest"]
        self.banner("PORTFOLIO")
        for k, v in LedgerFormatter.portfolio_rows(bt["portfolio"]):
            print(f"  {k:<30} {v}")
        self.banner("TRADE LEDGER  (open trades: Exit Price = CMP)")
        self.table(LedgerFormatter.sheet_ledger(bt["ledger"], r["settings"]).fillna(""), 40)

        self.banner("BACKTEST REPORT")
        self.statistics(bt["report"])
        self.banner("MONTHLY RETURNS %")
        self.table(bt["monthly"].fillna(""), 40)

        m = bt["summary"]
        self.banner(f"BACKTEST  {m['start']} → {m['end']}  ({m['years']} yrs)")
        pairs = [
            ("Final equity", f"₹{m['final_equity']:,.0f}"), ("Total return", f"{m['total_return_pct']}%"),
            ("CAGR", f"{m['cagr_pct']}%"), ("Buy & hold CAGR", f"{m['benchmark_cagr_pct']}%"),
            ("Max drawdown", f"{m['max_drawdown_pct']}%"), ("Buy & hold max DD", f"{m['benchmark_max_drawdown_pct']}%"),
            ("Sharpe", m["sharpe"]), ("Profit factor", m["profit_factor"]),
            ("Closed trades", m["closed_trades"]), ("Win rate", f"{m['win_rate_pct']}% (need {m['breakeven_win_rate_pct']}%)"),
            ("Avg win / loss", f"₹{m['avg_win']:,.0f} / ₹{m['avg_loss']:,.0f}"), ("Avg hold", f"{m['avg_hold_days']} days"),
            ("Realized P&L", f"₹{m['realized_pnl']:,.0f}"), ("Unrealized P&L", f"₹{m['unrealized_pnl']:,.0f} ({m['open_positions']} open)"),
            ("Avg capital invested", f"{m['avg_invested_pct']}%"), ("Signals skipped", f"{m['skipped_no_slot']} no slot, {m['skipped_no_cash']} no cash"),
        ]
        for i in range(0, len(pairs), 2):
            (a, b), (c, d) = pairs[i], pairs[i + 1]
            print(f"  {a:<22} {str(b):<26} │  {c:<22} {d}")

        t = bt["trust"]
        self.banner(f"SHOULD YOU TRUST IT?  {t['score']}/100 — {t['verdict']}")
        icon = {CheckStatus.PASS: "✅", CheckStatus.WARN: "⚠️ ", CheckStatus.FAIL: "❌"}
        for c in t["checks"]:
            print(f"  {icon[c['status']]} {c['check']:<24} {c['detail']}")
        print()
        for cav in t["caveats"]:
            print(f"  • {cav}")

        self.banner("YEAR BY YEAR")
        self.table(bt["yearly"])
        self.banner("EXIT REASONS")
        self.table(bt["exit_breakdown"])
        self.banner("TOP / BOTTOM STOCKS")
        self.table(bt["per_symbol"].head(10))
        print("  …")
        self.table(bt["per_symbol"].tail(5))
        self.equity_ascii(bt["equity_curve"])



    def statistics(self, sections: list[dict]):
        for sec in sections:
            print(f"\n  {sec['title']:<40} {sec['headline']:>22}")
            print("  " + "─" * 63)
            for r in sec["rows"]:
                print(f"    {r['label']:<38} {LedgerFormatter.fmt_stat(r):>22}")



    def equity_ascii(self, curve: pd.DataFrame, width: int = 80, height: int = 14):
        self.banner("EQUITY CURVE  (█ strategy, · buy & hold)")
        step = max(1, len(curve) // width)
        eq = curve["equity"].values[::step]
        bm = curve["benchmark"].values[::step]
        lo, hi = min(eq.min(), bm.min()), max(eq.max(), bm.max())
        span = (hi - lo) or 1
        for row in range(height, 0, -1):
            level = lo + span * row / height
            line = "".join("█" if e >= level else ("·" if b >= level else " ") for e, b in zip(eq, bm))
            print(f"  ₹{level:>13,.0f} │{line}")
        print(" " * 17 + "└" + "─" * len(eq))
        print(" " * 18 + f"{curve['date'].iloc[0].date()}" + " " * max(1, len(eq) - 20) + f"{curve['date'].iloc[-1].date()}")
