"""Routes. Each handler only parses the request, calls a service and returns a typed model."""
from . import autopilot, books, broker, charts, crypto, ema, live, orders, push, runs, system, trading, upstox, us, wealth, weekly_plan

PUBLIC_ROUTERS = [system.public_router, upstox.public_router]   # no sign-in needed
ROUTERS = [weekly_plan.router, system.router, runs.router, upstox.router, charts.router, orders.router, broker.router, ema.router,
           push.router, books.router, trading.router, autopilot.router,
           autopilot.market_router, wealth.router, crypto.router, us.router, live.router]
