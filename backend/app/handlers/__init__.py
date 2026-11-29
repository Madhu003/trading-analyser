"""Routes. Each handler only parses the request, calls a service and returns a typed model."""
from . import broker, charts, orders, runs, system, upstox

ROUTERS = [system.router, runs.router, upstox.router, charts.router, orders.router, broker.router]
