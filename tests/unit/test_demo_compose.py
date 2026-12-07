"""Guards for docker-compose.demo.yml, the second copy of the stack that is shown over a tunnel.

The file is an overlay, so what it must NOT change matters as much as what it sets: a mistake here
can publish a port or turn a development setting on for a stack a stranger can reach."""

from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from app.core.config import Settings

ROOT = Path(__file__).resolve().parent.parent.parent
APP_SERVICES = ("api", "worker", "beat", "worker-embed")


class Replaced:
    """What `!override` (replace the base value) or `!reset` (remove it) produce when loaded."""

    def __init__(self, tag: str, value: Any) -> None:
        self.tag = tag
        self.value = value


class ComposeLoader(yaml.SafeLoader):  # type: ignore[misc]  # PyYAML ships no type hints
    """SafeLoader that understands Compose's two merge tags and keeps them visible."""


def _tagged(tag: str) -> Any:
    def construct(loader: yaml.SafeLoader, node: yaml.Node) -> Replaced:
        if isinstance(node, yaml.SequenceNode):
            return Replaced(tag, loader.construct_sequence(node, deep=True))
        if isinstance(node, yaml.MappingNode):
            return Replaced(tag, loader.construct_mapping(node, deep=True))
        return Replaced(tag, loader.construct_scalar(node))

    return construct


ComposeLoader.add_constructor("!override", _tagged("override"))
ComposeLoader.add_constructor("!reset", _tagged("reset"))


def load(name: str) -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.load((ROOT / name).read_text(encoding="utf-8"), ComposeLoader)
    return loaded


@pytest.fixture(scope="module")
def base() -> dict[str, Any]:
    return load("docker-compose.yml")


@pytest.fixture(scope="module")
def demo() -> dict[str, Any]:
    return load("docker-compose.demo.yml")


@pytest.fixture(scope="module")
def services(demo: dict[str, Any]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = demo["services"]
    return result


def test_it_is_a_separate_project_with_its_own_images(
    base: dict[str, Any], demo: dict[str, Any], services: dict[str, Any]
) -> None:
    assert demo["name"] == "remote-job-radar-demo" != base["name"]  # its own volume and networks
    base_images = {service.get("image") for service in base["services"].values()}
    base_images.add(base["x-app"]["image"])
    own = {services[name]["image"] for name in (*APP_SERVICES, "web", "tools")}

    assert own == {"remote-job-radar-demo:dev", "remote-job-radar-web-demo:dev"}
    assert own.isdisjoint(base_images)  # a build here never retags the development images


def test_it_adds_only_the_tools_service(base: dict[str, Any], services: dict[str, Any]) -> None:
    assert set(services) - set(base["services"]) == {"tools"}
    assert "container_name" not in str(services)


def test_only_the_dashboard_is_published_and_only_on_localhost(
    base: dict[str, Any], services: dict[str, Any]
) -> None:
    api_ports = services["api"]["ports"]
    web_ports = services["web"]["ports"]

    assert isinstance(api_ports, Replaced) and api_ports.tag == "reset"  # the base publishes 8000
    assert web_ports.tag == "override" and web_ports.value == [
        "127.0.0.1:${DEMO_WEB_PORT:-3200}:3000"
    ]
    assert all("ports" not in services[name] for name in ("db", "tools"))  # nothing else adds one
    assert "3000:3000" not in str(web_ports.value)  # the development server's port stays free
    assert "ports" not in base["services"]["db"]


@pytest.mark.parametrize("name", APP_SERVICES)
def test_app_services_use_the_demo_env_file_never_the_development_one(
    services: dict[str, Any], name: str
) -> None:
    env_file = services[name]["env_file"]

    assert env_file.tag == "override" and env_file.value == [".env.demo"]  # `.env` is not read


def test_the_web_service_still_gets_no_env_file(services: dict[str, Any]) -> None:
    assert "env_file" not in services["web"]  # the env file holds SECRET_KEY


@pytest.mark.parametrize("name", APP_SERVICES)
def test_app_services_are_pinned_to_production_without_a_model(
    services: dict[str, Any], name: str
) -> None:
    env = services[name]["environment"]

    assert env["ENV"] == "production"  # so the app refuses a weak setting
    assert env["LLM_PROVIDER"] == "none" and env["LLM_EXTRACTION_ENABLED"] == "false"
    assert env["GEMINI_API_KEY"] == ""
    assert env["REGISTRATION_ENABLED"] == "false"  # no stranger can create an account


def test_the_database_password_is_required_and_is_not_the_example_one(
    services: dict[str, Any],
) -> None:
    urls = [services[name]["environment"]["DATABASE_URL"] for name in APP_SERVICES]
    urls.append(services["tools"]["environment"]["DATABASE_URL"])
    passwords = [services["db"]["environment"]["POSTGRES_PASSWORD"], *urls]

    assert all("${DEMO_DB_PASSWORD:?" in value for value in passwords)  # no default to fall back to
    assert all(":postgres@" not in value for value in urls)


def test_the_web_server_trusts_one_proxy_and_the_secret_is_required(
    services: dict[str, Any],
) -> None:
    env = services["web"]["environment"]

    assert env["TRUSTED_PROXY_COUNT"] == "1"
    assert env["PROXY_SHARED_SECRET"].startswith("${PROXY_SHARED_SECRET:?")
    assert env["REGISTRATION_ENABLED"] == "false"
    # Without a tunnel the address falls back to the local one, which is http: no HSTS header.
    assert env["APP_ORIGIN"] == "${DEMO_APP_ORIGIN:-http://127.0.0.1:${DEMO_WEB_PORT:-3200}}"


def test_the_tools_service_is_opt_in_and_reaches_only_the_database(
    services: dict[str, Any],
) -> None:
    tools = services["tools"]

    assert tools["profiles"] == ["tools"]  # `up` does not start it
    assert tools["network_mode"] == "service:db"  # the scripts accept only a local database
    assert tools["volumes"] == [
        "./scripts:/app/scripts:ro",
        "./tests/fixtures:/app/tests/fixtures:ro",
    ]
    assert tools["environment"]["ENV"] == "development"  # the scripts refuse production
    assert tools["command"] == ["python", "-m", "scripts.seed_demo"]
    assert all("profiles" not in services[name] for name in (*APP_SERVICES, "web", "db"))


def test_the_example_env_file_holds_placeholders_only_and_production_refuses_it() -> None:
    path = ROOT / ".env.demo.example"
    lines = path.read_text(encoding="utf-8").splitlines()
    values = dict(line.split("=", 1) for line in lines if "=" in line and not line.startswith("#"))

    assert [key for key, value in values.items() if value == "REPLACE_ME"] == [
        "SECRET_KEY",
        "DEMO_DB_PASSWORD",
        "PROXY_SHARED_SECRET",
    ]
    assert values["LLM_PROVIDER"] == "none" and values["REGISTRATION_ENABLED"] == "false"
    assert "GEMINI_API_KEY" not in values
    with pytest.raises(ValidationError):  # the placeholder secret is refused, so it cannot be used
        Settings(  # type: ignore[call-arg]
            _env_file=path,
            env="production",
            database_url="postgresql+asyncpg://postgres:a-long-random-one@db:5432/jobradar",
            redis_url="redis://redis:6379/0",
        )


def test_git_ignores_the_real_env_file_but_keeps_the_example() -> None:
    ignore = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()

    assert ".env.*" in ignore and ignore.index("!.env.demo.example") > ignore.index(".env.*")
