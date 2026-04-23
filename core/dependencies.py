from typing import Annotated
from contextlib import asynccontextmanager

import httpx
from fastapi import Depends, FastAPI, Request

from core.http_client import build_client


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Manage the full lifecycle of shared resources.
    One httpx.AsyncClient for the entire app lifetime — no per-request overhead.
    """
    settings: Settings = app.state.settings
    async with build_client(settings) as client:
        app.state.http_client = client
        yield
    # Client is cleanly closed after yield — connections drained gracefully


def get_http_client(request: Request) -> httpx.AsyncClient:
    return request.app.state.http_client


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


# Typed aliases for clean injection at the route level
HttpClientDep = Annotated[httpx.AsyncClient, Depends(get_http_client)]
SettingsDep = Annotated[Settings, Depends(get_app_settings)]
