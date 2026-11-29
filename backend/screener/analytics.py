"""
Everything computed from a finished backtest: the trade ledger, portfolio summary, performance
metrics, the AmiBroker-style statistics report and the "should you trust it?" checks.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .constants import (
    GAP_SUFFIX, TRADING_DAYS_PER_YEAR, CheckStatus, ExitReason, SizingMode, StatKind, Tone, TradeStatus,
)
from .settings import Settings


class TradeLedger:
    """Closed + open trades in one table (tracking-sheet layout) and the portfolio summary block."""

    COLUMNS = ["symbol", "entry_date", "exit_date", "entry_price", "hold_days", "bars_held", "cmp", "initial_sl", "tsl",
               "stop_loss", "target", "exit_price", "qty", "invested", "charges", "pnl", "pnl_pct", "exit_reason", "status"]

    def __init__(self, settings: Settings):
        self.s = settings

    def build(self, trades: pd.DataFrame, open_pos: pd.DataFrame, cmp: dict[str, float]) -> pd.DataFrame:
        """Oldest entry first, numbered SR 1..n."""
        frames = [f for f in (trades, open_pos) if not f.empty]
        if not frames:
            led = pd.DataFrame(columns=self.COLUMNS)
        else:
            led = pd.concat(frames, ignore_index=True)
            led["cmp"] = led["symbol"].map(lambda x: round(cmp.get(x, float("nan")), 2))
            led = led[self.COLUMNS].sort_values(["entry_date", "symbol"]).reset_index(drop=True)
        led.insert(0, "sr", range(1, len(led) + 1))
        return led.rename(columns={"hold_days": "days_held", "pnl_pct": "ret_pct", "exit_reason": "remarks"})

    def summary(self, ledger: pd.DataFrame, cash: float) -> dict:
        s = self.s
        is_open = ledger["status"] == TradeStatus.OPEN
        op, cl = ledger[is_open], ledger[~is_open]
        realized = float(cl["pnl"].sum())
        unrealized = float(op["pnl"].sum())
        net = realized + unrealized
        deployed = float(ledger["invested"].sum())
        market_value = float((op["qty"] * op["cmp"]).sum())
        remarks = ledger["remarks"].astype(str).str.replace(GAP_SUFFIX, "", regex=False)
        return {
            "starting_capital": s.capital,
            "invested_capital": round(float(op["invested"].sum()), 2),
            "current_cash": round(cash, 2),
            "market_value": round(market_value, 2),
            "portfolio_value": round(cash + market_value, 2),
            "net_pnl": round(net, 2),
            "realized_pnl": round(realized, 2),
            "unrealized_pnl": round(unrealized, 2),
            "capital_per_stock": s.capital_per_stock if s.sizing_mode == SizingMode.FIXED_AMOUNT else None,
            "sizing": (f"₹{s.capital_per_stock:,.0f} per stock" if s.sizing_mode == SizingMode.FIXED_AMOUNT
                       else f"{s.risk_per_trade_pct}% risk per trade"),
            "net_return_pct": round(net / deployed * 100, 2) if deployed else 0.0,  # on money deployed
            "return_on_capital_pct": round(net / s.capital * 100, 2),
            "total_trades": len(ledger),
            "open_trades": int(is_open.sum()),
            "closed_trades": len(cl),
            "tgt_hit": int((remarks == ExitReason.TGT_HIT).sum()),
            "tsl_hit": int((remarks == ExitReason.TSL_HIT).sum()),
            "sl_hit": int((remarks == ExitReason.SL_HIT).sum()),
        }


class PerformanceAnalyzer:
    """Benchmark, return / risk metrics and period tables from the equity curve and trades."""

    MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

    def __init__(self, settings: Settings):
        self.s = settings

    # ------------------------------------------------------------ primitives
    @staticmethod
    def max_drawdown(series: pd.Series) -> float:
        return float(((series / series.cummax()) - 1).min() * 100) if len(series) else 0.0

    @staticmethod
    def cagr(first: float, last: float, days: int) -> float:
        years = max(days / 365.25, 1e-9)
        return ((last / first) ** (1 / years) - 1) * 100 if first > 0 and last > 0 else 0.0

    @staticmethod
    def sharpe(equity: pd.Series) -> float:
        rets = equity.pct_change().dropna()
        return float(rets.mean() / rets.std() * np.sqrt(TRADING_DAYS_PER_YEAR)) if rets.std() > 0 else 0.0

    # ------------------------------------------------------------ curves
    def benchmark_curve(self, daily: pd.DataFrame) -> pd.DataFrame:
        """Equal-weight buy & hold of the same universe from the first day (no costs)."""
        px = daily.pivot(index="Date", columns="Symbol", values="Close").sort_index().ffill()
        px = px.loc[:, px.iloc[0] > 0]  # only stocks with a valid price on day one
        if px.empty:
            return pd.DataFrame({"date": [], "benchmark": []})
        norm = px / px.iloc[0]
        return pd.DataFrame({"date": norm.index, "benchmark": (norm.mean(axis=1) * self.s.capital).values})

    def with_benchmark(self, curve: pd.DataFrame, daily: pd.DataFrame) -> pd.DataFrame:
        curve = curve.merge(self.benchmark_curve(daily), on="date", how="left")
        curve["benchmark"] = curve["benchmark"].ffill()
        curve["drawdown_pct"] = (curve["equity"] / curve["equity"].cummax() - 1) * 100
        curve["benchmark_drawdown_pct"] = (curve["benchmark"] / curve["benchmark"].cummax() - 1) * 100
        return curve

    # ------------------------------------------------------------ metrics
    def metrics(self, trades: pd.DataFrame, open_pos: pd.DataFrame, curve: pd.DataFrame) -> dict:
        s = self.s
        eq = curve["equity"]
        days = (curve["date"].iloc[-1] - curve["date"].iloc[0]).days
        n = len(trades)
        wins = trades[trades["pnl"] > 0] if n else trades
        losses = trades[trades["pnl"] <= 0] if n else trades
        gross_win = float(wins["pnl"].sum()) if n else 0.0
        gross_loss = float(-losses["pnl"].sum()) if n else 0.0
        unrealized = float(open_pos["unrealized_pnl"].sum()) if len(open_pos) else 0.0
        bench = curve["benchmark"].dropna()
        return {
            "start": curve["date"].iloc[0].date().isoformat(),
            "end": curve["date"].iloc[-1].date().isoformat(),
            "years": round(days / 365.25, 2),
            "initial_capital": s.capital,
            "final_equity": round(float(eq.iloc[-1]), 2),
            "total_return_pct": round((eq.iloc[-1] / s.capital - 1) * 100, 2),
            "cagr_pct": round(self.cagr(s.capital, eq.iloc[-1], days), 2),
            "max_drawdown_pct": round(self.max_drawdown(eq), 2),
            "sharpe": round(self.sharpe(eq), 2),
            "benchmark_return_pct": round((bench.iloc[-1] / s.capital - 1) * 100, 2) if len(bench) else None,
            "benchmark_cagr_pct": round(self.cagr(s.capital, bench.iloc[-1], days), 2) if len(bench) else None,
            "benchmark_max_drawdown_pct": round(self.max_drawdown(bench), 2) if len(bench) else None,
            "closed_trades": n,
            "wins": len(wins),
            "losses": len(losses),
            "win_rate_pct": round(len(wins) / n * 100, 2) if n else 0.0,
            "breakeven_win_rate_pct": round(s.stop_loss_pct / (s.stop_loss_pct + s.target_pct) * 100, 2),
            "avg_win": round(float(wins["pnl"].mean()), 2) if len(wins) else 0.0,
            "avg_loss": round(float(losses["pnl"].mean()), 2) if len(losses) else 0.0,
            "profit_factor": round(gross_win / gross_loss, 2) if gross_loss > 0 else None,
            "expectancy_per_trade": round(float(trades["pnl"].mean()), 2) if n else 0.0,
            "realized_pnl": round(gross_win - gross_loss, 2),
            "unrealized_pnl": round(unrealized, 2),
            "open_positions": len(open_pos),
            "avg_hold_days": round(float(trades["hold_days"].mean()), 1) if n else 0.0,
            "avg_invested_pct": round(float(curve["invested_pct"].mean()), 1),
        }

    # ------------------------------------------------------------ tables
    def yearly(self, curve: pd.DataFrame) -> pd.DataFrame:
        c = curve.set_index("date")
        rows, prev_eq, prev_b = [], None, None
        for year, g in c.groupby(c.index.year):
            start_eq = prev_eq if prev_eq is not None else g["equity"].iloc[0]
            start_b = prev_b if prev_b is not None else g["benchmark"].iloc[0]
            rows.append({
                "year": int(year),
                "strategy_pct": round((g["equity"].iloc[-1] / start_eq - 1) * 100, 2),
                "benchmark_pct": round((g["benchmark"].iloc[-1] / start_b - 1) * 100, 2),
                "max_drawdown_pct": round(self.max_drawdown(g["equity"]), 2),
            })
            prev_eq, prev_b = g["equity"].iloc[-1], g["benchmark"].iloc[-1]
        return pd.DataFrame(rows)

    def monthly(self, curve: pd.DataFrame) -> pd.DataFrame:
        """Month-by-month % return (rows = years, columns = Jan..Dec, full_year)."""
        eq = curve.set_index("date")["equity"]
        month_end = eq.resample("ME").last()
        prev = month_end.shift(1)
        prev.iloc[0] = eq.iloc[0]
        m = (month_end / prev - 1) * 100
        out = pd.DataFrame({"year": m.index.year, "month": m.index.month, "ret": m.values})
        table = out.pivot(index="year", columns="month", values="ret").round(2)
        table.columns = [self.MONTHS[c - 1] for c in table.columns]
        year_end = eq.resample("YE").last()
        yprev = year_end.shift(1)
        yprev.iloc[0] = eq.iloc[0]
        table["full_year"] = ((year_end / yprev - 1) * 100).round(2).values
        return table.reset_index()

    @staticmethod
    def exit_breakdown(ledger: pd.DataFrame) -> pd.DataFrame:
        if ledger.empty:
            return pd.DataFrame()
        g = ledger.groupby("remarks")
        return pd.DataFrame({
            "count": g["pnl"].count(), "total_pnl": g["pnl"].sum().round(2), "avg_pnl": g["pnl"].mean().round(2),
            "avg_ret_pct": g["ret_pct"].mean().round(2), "avg_days": g["days_held"].mean().round(1),
        }).reset_index()

    @staticmethod
    def per_symbol(trades: pd.DataFrame) -> pd.DataFrame:
        if trades.empty:
            return pd.DataFrame()
        g = trades.groupby("symbol")["pnl"]
        out = pd.DataFrame({
            "trades": g.count(), "total_pnl": g.sum().round(2),
            "win_rate_pct": (g.apply(lambda x: (x > 0).mean()) * 100).round(1),
            "best": g.max().round(2), "worst": g.min().round(2),
        }).reset_index()
        return out.sort_values("total_pnl", ascending=False).reset_index(drop=True)


class TrustEvaluator:
    """Plain-language checks on whether a backtest result deserves belief."""

    CAVEATS = [
        "Survivorship bias: the test uses today's NIFTY 100 list, so stocks that fell out of the index "
        "(the losers) are missing. Real results would likely be worse.",
        "Fills assume you buy at the next day's open and exit exactly at stop/target unless the price gaps past it.",
        "Past performance does not guarantee future results. Start with small positions.",
    ]

    def __init__(self, settings: Settings):
        self.s = settings

    def evaluate(self, m: dict) -> dict:
        s = self.s
        checks = []

        def add(name, status, detail):
            checks.append({"check": name, "status": status, "detail": detail})

        n = m["closed_trades"]
        add("Sample size", CheckStatus.PASS if n >= 30 else CheckStatus.WARN if n >= 10 else CheckStatus.FAIL,
            f"{n} closed trades. Under 30 and the win rate is mostly luck.")

        pf = m["profit_factor"]
        if pf is None:
            add("Profit factor", CheckStatus.WARN if n == 0 else CheckStatus.PASS, "No losing trades yet — not enough evidence.")
        else:
            add("Profit factor", CheckStatus.PASS if pf >= 1.5 else CheckStatus.WARN if pf >= 1.0 else CheckStatus.FAIL,
                f"{pf}: rupees won per rupee lost. Above 1.5 is solid, below 1 loses money.")

        edge = m["win_rate_pct"] - m["breakeven_win_rate_pct"]
        add("Win rate vs break-even", CheckStatus.PASS if edge >= 5 else CheckStatus.WARN if edge >= 0 else CheckStatus.FAIL,
            f"Won {m['win_rate_pct']}% vs {m['breakeven_win_rate_pct']}% needed to break even with "
            f"{s.stop_loss_pct:g}% stop / {s.target_pct:g}% target.")

        if m["benchmark_cagr_pct"] is not None:
            diff = m["cagr_pct"] - m["benchmark_cagr_pct"]
            add("Beats buy & hold", CheckStatus.PASS if diff >= 2 else CheckStatus.WARN if diff >= 0 else CheckStatus.FAIL,
                f"Strategy CAGR {m['cagr_pct']}% vs equal-weight buy & hold {m['benchmark_cagr_pct']}%.")

        dd = m["max_drawdown_pct"]
        add("Drawdown", CheckStatus.PASS if dd > -25 else CheckStatus.WARN if dd > -40 else CheckStatus.FAIL,
            f"Worst peak-to-trough fall {dd}%. Could you sit through that without quitting?")

        total = m["realized_pnl"] + m["unrealized_pnl"]
        share = m["unrealized_pnl"] / total if total > 0 else 0
        add("Result is realized", CheckStatus.PASS if share < 0.4 else CheckStatus.WARN,
            f"{share * 100:.0f}% of the profit sits in {m['open_positions']} still-open trades that can still reverse.")

        if m["years"] < 5:
            add("Test length", CheckStatus.WARN, f"Only {m['years']} years tested — include a bear market (2008, 2020, 2022).")
        else:
            add("Test length", CheckStatus.PASS, f"{m['years']} years tested.")

        points = {CheckStatus.PASS: 2, CheckStatus.WARN: 1, CheckStatus.FAIL: 0}
        score = sum(points[c["status"]] for c in checks) / (2 * len(checks))
        return {"score": round(score * 100), "verdict": self._verdict(score, checks), "checks": checks,
                "caveats": list(self.CAVEATS)}

    @staticmethod
    def _verdict(score: float, checks: list[dict]) -> str:
        failed = [c["check"] for c in checks if c["status"] == CheckStatus.FAIL]
        if score >= 0.75 and not failed:
            return "Credible — start with small positions"
        if failed == ["Beats buy & hold"]:
            return "The edge is real, but plain buy & hold did better"
        if score >= 0.5:
            return "Mixed — dig deeper before risking money"
        return "Not trustworthy as configured"


class StatisticsReport:
    """
    AmiBroker-style "Statistics" report. Open trades are valued at CMP and counted, as AmiBroker
    does when a backtest ends with positions still open.
    Each row: {label, value, kind (money|pct|num|int|text), tone (pos|neg|"")}
    """

    def __init__(self, settings: Settings):
        self.s = settings

    @staticmethod
    def row(label, value, kind=StatKind.MONEY, tone=None) -> dict:
        if tone is None:
            tone = Tone.NONE if kind in (StatKind.INT, StatKind.TEXT) or not isinstance(value, (int, float)) or value == 0 else (
                Tone.POS if value > 0 else Tone.NEG)
        return {"label": label, "value": None if value is None or (isinstance(value, float) and not math.isfinite(value)) else value,
                "kind": kind, "tone": tone}

    @staticmethod
    def longest_streak(flags: pd.Series) -> int:
        best = run = 0
        for f in flags:
            run = run + 1 if f else 0
            best = max(best, run)
        return best

    def build(self, ledger: pd.DataFrame, curve: pd.DataFrame) -> list[dict]:
        s, row, pa = self.s, self.row, PerformanceAnalyzer
        eq = curve["equity"]
        days = (curve["date"].iloc[-1] - curve["date"].iloc[0]).days
        end_cap = float(eq.iloc[-1])
        net = end_cap - s.capital
        net_pct = net / s.capital * 100
        exposure = float(curve["invested_pct"].mean())
        cagr = pa.cagr(s.capital, end_cap, days)
        dd_pct = pa.max_drawdown(eq)
        dd_abs = float((eq - eq.cummax()).min())
        sharpe = pa.sharpe(eq)
        ulcer = float(np.sqrt((((eq / eq.cummax()) - 1) * 100).pow(2).mean()))
        costs = float(ledger["charges"].sum()) if len(ledger) else 0.0

        n = len(ledger)
        win = ledger[ledger["pnl"] > 0]
        loss = ledger[ledger["pnl"] <= 0]
        gross_win, gross_loss = float(win["pnl"].sum()), float(loss["pnl"].sum())
        avg_win = float(win["pnl"].mean()) if len(win) else 0.0
        avg_loss = float(loss["pnl"].mean()) if len(loss) else 0.0
        rar = cagr / exposure * 100 if exposure else 0.0

        return [
            {"title": "Statistics", "headline": "All trades", "rows": [
                row("Initial capital", s.capital, tone=Tone.NONE),
                row("Ending capital", end_cap, tone=Tone.NONE),
                row("Net Profit", net),
                row("Net Profit %", net_pct, StatKind.PCT),
                row("Exposure %", exposure, StatKind.PCT, Tone.NONE),
                row("Net Risk Adjusted Return %", net_pct / exposure * 100 if exposure else 0.0, StatKind.PCT),
                row("Annual Return %", cagr, StatKind.PCT),
                row("Risk Adjusted Return %", rar, StatKind.PCT),
                row("Total transaction costs", costs, tone=Tone.NONE),
            ]},
            {"title": "All trades", "headline": str(n), "rows": [
                row("Avg. Profit/Loss", float(ledger["pnl"].mean()) if n else 0.0),
                row("Avg. Profit/Loss %", float(ledger["ret_pct"].mean()) if n else 0.0, StatKind.PCT),
                row("Avg. Bars Held", float(ledger["bars_held"].mean()) if n else 0.0, StatKind.NUM, Tone.NONE),
            ]},
            self._side(ledger, win, "Winners", "Total Profit", "Avg. Profit", "Largest win", "max"),
            self._side(ledger, loss, "Losers", "Total Loss", "Avg. Loss", "Largest loss", "min"),
            {"title": "Drawdown & ratios", "headline": "", "rows": [
                row("Max. system drawdown", dd_abs),
                row("Max. system % drawdown", dd_pct, StatKind.PCT),
                row("Recovery Factor", net / abs(dd_abs) if dd_abs else None, StatKind.NUM),
                row("CAR/MaxDD", cagr / abs(dd_pct) if dd_pct else None, StatKind.NUM),
                row("RAR/MaxDD", rar / abs(dd_pct) if dd_pct else None, StatKind.NUM),
                row("Profit Factor", gross_win / abs(gross_loss) if gross_loss else None, StatKind.NUM),
                row("Payoff Ratio", avg_win / abs(avg_loss) if avg_loss else None, StatKind.NUM),
                row("Sharpe Ratio of trades", sharpe, StatKind.NUM),
                row("Ulcer Index", ulcer, StatKind.NUM, Tone.NONE),
                row("Ulcer Performance Index", (cagr - 0) / ulcer if ulcer else None, StatKind.NUM),
            ]},
        ]

    def _side(self, ledger, df, title, total_label, avg_label, largest_label, pick) -> dict:
        row, n = self.row, len(ledger)
        if df.empty:
            return {"title": title, "headline": "0 (0.00 %)", "rows": []}
        big = df.loc[df["pnl"].idxmax() if pick == "max" else df["pnl"].idxmin()]
        flags = ledger.sort_values("exit_date", na_position="last")["pnl"].gt(0)
        return {
            "title": title,
            "headline": f"{len(df)} ({len(df) / n * 100:.2f} %)",
            "rows": [
                row(total_label, float(df["pnl"].sum())),
                row(avg_label, float(df["pnl"].mean())),
                row(f"{avg_label} %", float(df["ret_pct"].mean()), StatKind.PCT),
                row("Avg. Bars Held", float(df["bars_held"].mean()), StatKind.NUM, Tone.NONE),
                row("Max. Consecutive", self.longest_streak(flags if pick == "max" else ~flags), StatKind.INT),
                row(largest_label, float(big["pnl"])),
                row(f"# bars in {largest_label.lower()}", int(big["bars_held"]), StatKind.INT),
            ],
        }
