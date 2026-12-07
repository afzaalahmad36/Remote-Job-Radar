"""The interactive docs and the schema are served outside production only."""

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import create_app
from scripts.export_openapi import render_schema

DOC_PATHS = ["/docs", "/redoc", "/openapi.json"]


def client_for(env: str) -> AsyncClient:
    app = create_app(make_app_settings(env))
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def make_app_settings(env: str) -> Settings:
    values = {
        "database_url": "postgresql+asyncpg://u:a-long-random-one@db:5432/jobradar",
        "redis_url": "redis://redis:6379/0",
        "secret_key": "x" * 40,
        "registration_enabled": False,
        "env": env,
    }
    return Settings(_env_file=None, **values)  # type: ignore[arg-type]


@pytest.mark.parametrize("path", DOC_PATHS)
async def test_production_does_not_serve_the_docs_or_the_schema(path: str) -> None:
    async with client_for("production") as client:
        response = await client.get(path)

    assert response.status_code == 404
    assert "swagger" not in response.text.lower()
    assert "openapi" not in response.text.lower()


@pytest.mark.parametrize("env", ["development", "test"])
@pytest.mark.parametrize("path", DOC_PATHS)
async def test_other_environments_serve_them(env: str, path: str) -> None:
    async with client_for(env) as client:
        assert (await client.get(path)).status_code == 200


def test_the_schema_can_still_be_built_in_code_in_production() -> None:
    schema = create_app(make_app_settings("production")).openapi()

    assert "/api/v1/health" in schema["paths"]


def test_the_exported_schema_does_not_depend_on_the_environment() -> None:
    development = create_app(make_app_settings("development")).openapi()
    production = create_app(make_app_settings("production")).openapi()

    assert development == production
    assert render_schema().startswith("{")
