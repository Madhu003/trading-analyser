"""
FastAPI dependency providers: how handlers get settings, repositories and services.
Settings are loaded per request, so config.yaml / token changes apply without a restart.
"""
from __future__ import annotations

from functools import lru_cache

from fastapi import Depends

from screener.repositories import Repositories
from screener.settings import Settings

from .config import AppConfig
from .services import (AutoPilotService, BooksService, ReportsService, BrokerService, ChartService, EmaService, OrdersAppService, PushService, RunService,
                       IndexService, StorageService, SystemService, TrackerService, TradingService,
                       UpstoxService, WealthService, CryptoService, UsService)


@lru_cache
def get_config() -> AppConfig:
    return AppConfig()


def get_settings() -> Settings:
    return Settings.load()


def get_repositories(settings: Settings = Depends(get_settings)) -> Repositories:
    return Repositories.for_schema(settings.db_schema)


def get_run_service(repos: Repositories = Depends(get_repositories)) -> RunService:
    return RunService(repos.runs)


def get_system_service(settings: Settings = Depends(get_settings),
                       repos: Repositories = Depends(get_repositories)) -> SystemService:
    return SystemService(settings, repos)


def get_chart_service(repos: Repositories = Depends(get_repositories)) -> ChartService:
    return ChartService(repos)


def get_upstox_service(settings: Settings = Depends(get_settings),
                       repos: Repositories = Depends(get_repositories)) -> UpstoxService:
    return UpstoxService(settings, repos)


def get_orders_service(settings: Settings = Depends(get_settings)) -> OrdersAppService:
    return OrdersAppService(settings)


def get_broker_service(settings: Settings = Depends(get_settings)) -> BrokerService:
    return BrokerService(settings)


def get_ema_service(settings: Settings = Depends(get_settings),
                    repos: Repositories = Depends(get_repositories)) -> EmaService:
    return EmaService(settings, repos)


def get_push_service(repos: Repositories = Depends(get_repositories)) -> PushService:
    return PushService(repos, get_config())


def get_books_service(repos: Repositories = Depends(get_repositories)) -> BooksService:
    return BooksService(repos)


def get_reports_service(repos: Repositories = Depends(get_repositories)) -> ReportsService:
    return ReportsService(repos)


def get_tracker_service(repos: Repositories = Depends(get_repositories)) -> TrackerService:
    return TrackerService(repos)


def get_storage_service(repos: Repositories = Depends(get_repositories)) -> StorageService:
    return StorageService(repos)


def get_trading_service(repos: Repositories = Depends(get_repositories)) -> TradingService:
    return TradingService(repos)


def get_weekly_plan_service(settings: Settings = Depends(get_settings),
                             repos: Repositories = Depends(get_repositories)):
    from .services.autopilot import WeeklyPlanService

    return WeeklyPlanService(settings, repos)


def get_autopilot_service(settings: Settings = Depends(get_settings),
                          repos: Repositories = Depends(get_repositories)) -> AutoPilotService:
    return AutoPilotService(settings, repos)


def get_index_service(repos: Repositories = Depends(get_repositories)) -> IndexService:
    return IndexService(repos)


def get_wealth_service(settings: Settings = Depends(get_settings),
                       repos: Repositories = Depends(get_repositories)) -> WealthService:
    return WealthService(settings, repos)


def get_crypto_service(repos: Repositories = Depends(get_repositories)) -> CryptoService:
    return CryptoService(repos)


def get_us_service(settings: Settings = Depends(get_settings), repos: Repositories = Depends(get_repositories)) -> UsService:
    return UsService(repos, settings)
