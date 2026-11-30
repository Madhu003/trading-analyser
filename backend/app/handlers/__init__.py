"""Routes. Each handler only parses the request, calls a service and returns a typed model."""
from . import broker, charts, orders, runs, system, upstox

PUBLIC_ROUTERS = [system.public_router, upstox.public_router]   # no sign-in needed
ROUTERS = [system.router, runs.router, upstox.router, charts.router, orders.router, broker.router]
