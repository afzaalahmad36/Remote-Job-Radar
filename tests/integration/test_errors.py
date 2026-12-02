import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from app.core.exceptions import DomainError


class TeapotError(DomainError):
    status_code = 418
    code = "teapot"


@pytest.fixture
def app_with_test_routes(app: FastAPI) -> FastAPI:
    async def boom() -> None:
        raise TeapotError("I'm a teapot")

    async def needs_int(n: int) -> None:
        return None

    app.add_api_route("/boom", boom)
    app.add_api_route("/needs-int", needs_int)
    return app


async def test_unknown_route_returns_error_shape(client: AsyncClient) -> None:
    response = await client.get("/api/v1/nope")

    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found", "code": "http_404"}


@pytest.mark.usefixtures("app_with_test_routes")
async def test_domain_error_returns_error_shape(client: AsyncClient) -> None:
    response = await client.get("/boom")

    assert response.status_code == 418
    assert response.json() == {"detail": "I'm a teapot", "code": "teapot"}


@pytest.mark.usefixtures("app_with_test_routes")
async def test_validation_error_returns_error_shape(client: AsyncClient) -> None:
    response = await client.get("/needs-int", params={"n": "abc"})

    body = response.json()
    assert response.status_code == 422
    assert body["code"] == "validation_error"
    assert body["detail"][0]["loc"] == ["query", "n"]


class WithExtraError(DomainError):
    status_code = 409
    code = "with_extra"

    def __init__(self) -> None:
        # The extra fields can add to the body but never replace "detail" or "code".
        super().__init__("Look here", extra={"thing_id": "42", "code": "hijacked"})


@pytest.mark.usefixtures("app_with_test_routes")
async def test_a_domain_error_can_add_fields_but_not_replace_the_standard_ones(
    app_with_test_routes: FastAPI, client: AsyncClient
) -> None:
    async def with_extra() -> None:
        raise WithExtraError

    app_with_test_routes.add_api_route("/with-extra", with_extra)

    response = await client.get("/with-extra")

    assert response.status_code == 409
    assert response.json() == {"thing_id": "42", "detail": "Look here", "code": "with_extra"}
