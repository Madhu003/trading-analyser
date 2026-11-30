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
from .services import BrokerService, ChartService, OrdersAppService, RunService, SystemService, UpstoxService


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
