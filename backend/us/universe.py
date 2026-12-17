"""Fixed US trading universe: very liquid S&P 500 / NASDAQ-100 names and a few ETFs (Yahoo-style symbols, BRK-B uses a dash)."""
from __future__ import annotations

DEFAULT_STOCKS = [
    "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "AVGO", "BRK-B", "JPM",
    "LLY", "V", "UNH", "XOM", "MA", "COST", "HD", "PG", "JNJ", "NFLX",
    "ABBV", "BAC", "CRM", "ORCL", "CVX", "KO", "AMD", "WMT", "MRK", "PEP",
    "ADBE", "TMO", "CSCO", "ACN", "MCD", "LIN", "ABT", "QCOM", "TXN", "DIS",
    "INTU", "CAT", "GE", "AMAT", "IBM", "VZ", "PFE", "AMGN", "NOW", "ISRG",
    "GS", "UBER", "BKNG", "PLTR", "MU", "T", "LOW", "HON", "NKE", "PANW",
]
DEFAULT_ETFS = ["SPY", "QQQ", "TLT", "GLD"]
CASH_ETFS = ["SHV", "SGOV"]                      # where idle money can sit
ORB_STOCKS = ["NVDA", "AAPL", "TSLA", "MSFT", "META"]
INDEX_ETFS = ["SPY", "QQQ"]
