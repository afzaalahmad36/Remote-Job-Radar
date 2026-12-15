"""Guards for docker-compose.prod.yml, deploy/caddy/Caddyfile and .env.prod.example.

This is the stack that faces the internet, so what it must NOT do matters most: publish a port
besides 80 and 443, fall back to a development password, or let a visitor choose their address."""

from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from app.core.config import Settings

ROOT = Path(__file__).resolve().parent.parent.parent
APP_SERVICES = ("api", "worker", "beat", "worker-embed")


@pytest.fixture(scope="module")
def compose() -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load(
        (ROOT / "docker-compose.prod.yml").read_text(encoding="utf-8")
    )
    return loaded


@pytest.fixture(scope="module")
def services(compose: dict[str, Any]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = compose["services"]
    return result


@pytest.fixture(scope="module")
def caddyfile() -> str:
    return (ROOT / "deploy" / "caddy" / "Caddyfile").read_text(encoding="utf-8")


def test_it_is_its_own_project_with_exactly_these_services(
    compose: dict[str, Any], services: dict[str, Any]
) -> None:
    assert compose["name"] == "remote-job-radar-prod"
    assert set(services) == {
        "db",
        "redis",
        "migrate",
        "api",
        "worker",
        "worker-embed",
        "beat",
        "web",
        "caddy",
    }
    assert all("container_name" not in service for service in services.values())


def test_only_caddy_publishes_ports_and_only_80_and_443(services: dict[str, Any]) -> None:
    published = {name: service["ports"] for name, service in services.items() if "ports" in service}

    assert published == {"caddy": ["80:80", "443:443"]}  # TCP only: no HTTP/3, nothing else


def test_caddy_and_web_share_a_network_that_nothing_else_is_on(
    compose: dict[str, Any], services: dict[str, Any]
) -> None:
    on_edge = {name for name, s in services.items() if "edge" in s.get("networks", [])}

    assert on_edge == {"caddy", "web"}
    assert services["caddy"]["networks"] == ["edge"]  # not on the network with the database
    assert "edge" in compose["networks"]


def test_the_embedding_worker_has_no_route_to_the_internet(
    compose: dict[str, Any], services: dict[str, Any]
) -> None:
    assert compose["networks"]["embed"] == {"internal": True}
    assert services["worker-embed"]["networks"] == ["embed"]
    assert services["worker-embed"]["environment"]["HF_HUB_OFFLINE"] == "1"


@pytest.mark.parametrize("name", APP_SERVICES)
def test_app_services_are_pinned_to_production_without_a_model(
    services: dict[str, Any], name: str
) -> None:
    env = services[name]["environment"]

    assert env["ENV"] == "production"
    assert env["LLM_PROVIDER"] == "none" and env["LLM_EXTRACTION_ENABLED"] == "false"
    assert env["GEMINI_API_KEY"] == ""
    assert env["REGISTRATION_ENABLED"].startswith("${REGISTRATION_ENABLED:?")  # a choice
    # at most two PDF readers, each capped, so the api container's limit holds in the worst case
    assert env["CV_PDF_MEMORY_LIMIT_MB"] == "128"


def test_no_secret_has_a_default(compose: dict[str, Any]) -> None:
    """`${NAME:-x}` would let a forgotten setting fall back to a value that is in the repository."""
    text = (ROOT / "docker-compose.prod.yml").read_text(encoding="utf-8")
    secrets = (
        "DB_PASSWORD",
        "OWNER_DB_PASSWORD",
        "APP_DB_PASSWORD",
        "REDIS_PASSWORD",
        "PROXY_SHARED_SECRET",
        "SITE_ADDRESS",
    )

    for name in secrets:
        assert f"${{{name}:?" in text  # required
        assert f"${{{name}:-" not in text  # and never defaulted
    assert "postgres:postgres" not in text and ":change-me" not in text


def test_the_redis_password_is_required_and_reaches_every_app_service_in_one_url(
    services: dict[str, Any],
) -> None:
    for name in APP_SERVICES:
        url = services[name]["environment"]["REDIS_URL"]
        assert url == "redis://:${REDIS_PASSWORD:?set REDIS_PASSWORD in .env.prod}@redis:6379/0"
    redis = services["redis"]
    command = " ".join(redis["command"])

    assert "--requirepass" in command and '"$$REDIS_PASSWORD"' in command  # from the environment,
    assert "--maxmemory-policy noeviction" in command  # not in the process list; no silent drops
    assert "REDISCLI_AUTH" in redis["healthcheck"]["test"][1]  # the health check authenticates
    assert "ports" not in redis


def test_the_database_is_not_published_and_its_password_is_required(
    services: dict[str, Any],
) -> None:
    assert "ports" not in services["db"]
    assert services["db"]["environment"]["POSTGRES_PASSWORD"].startswith("${DB_PASSWORD:?")
    assert services["db"]["environment"]["OWNER_DB_PASSWORD"].startswith("${OWNER_DB_PASSWORD:?")
    assert services["db"]["environment"]["APP_DB_PASSWORD"].startswith("${APP_DB_PASSWORD:?")


@pytest.mark.parametrize("name", APP_SERVICES)
def test_links_in_emails_point_at_the_address_the_web_server_is_opened_at(
    services: dict[str, Any], name: str
) -> None:
    """One address, built the same way for both: they must never drift apart."""
    web_origin = services["web"]["environment"]["APP_ORIGIN"]

    assert services[name]["environment"]["PUBLIC_APP_URL"] == web_origin


def test_the_running_application_connects_as_the_restricted_role_never_the_superuser(
    services: dict[str, Any],
) -> None:
    for name in APP_SERVICES:
        url = services[name]["environment"]["DATABASE_URL"]

        assert url.startswith("postgresql+asyncpg://jobradar_app:${APP_DB_PASSWORD:?"), name
        assert "postgres:" not in url.split("@")[0] and "jobradar_owner" not in url, name
        assert "MIGRATION_DATABASE_URL" not in services[name]["environment"], name


def test_only_the_migrate_service_has_the_owner_role_and_it_runs_once_then_stops(
    services: dict[str, Any],
) -> None:
    migrate = services["migrate"]
    url = migrate["environment"]["MIGRATION_DATABASE_URL"]

    assert url.startswith("postgresql+asyncpg://jobradar_owner:${OWNER_DB_PASSWORD:?")
    assert migrate["command"] == ["alembic", "upgrade", "head"]
    assert migrate["restart"] == "no"  # a one-shot: it must not be started again when it exits
    assert "ports" not in migrate
    holders = [
        n for n, s in services.items() if "MIGRATION_DATABASE_URL" in s.get("environment", {})
    ]
    assert holders == ["migrate"]


def test_the_api_waits_for_the_migrations_and_does_not_run_them_itself(
    services: dict[str, Any],
) -> None:
    api = services["api"]

    assert api["depends_on"]["migrate"] == {"condition": "service_completed_successfully"}
    assert api["command"][0] == "uvicorn" and "alembic" not in " ".join(api["command"])
    assert "--no-proxy-headers" in api["command"]  # as the image's own command has it


@pytest.mark.parametrize("name", [*APP_SERVICES, "migrate"])
def test_the_passwords_of_the_other_roles_are_emptied_in_every_app_container(
    services: dict[str, Any], name: str
) -> None:
    """`env_file: .env.prod` would otherwise put them in the container's environment."""
    env = services[name]["environment"]

    assert services[name]["env_file"] == ".env.prod"
    assert env["DB_PASSWORD"] == "" and env["OWNER_DB_PASSWORD"] == ""
    assert env["APP_DB_PASSWORD"] == ""


def test_the_database_runs_the_role_setup_once_from_read_only_folders(
    services: dict[str, Any],
) -> None:
    volumes = services["db"]["volumes"]

    assert "./deploy/postgres/init:/docker-entrypoint-initdb.d:ro" in volumes
    assert "./deploy/postgres:/opt/jobradar-db:ro" in volumes
    assert (ROOT / "deploy" / "postgres" / "init" / "10-roles.sh").is_file()
    assert "/opt/jobradar-db/grants.sql" in (
        ROOT / "deploy" / "postgres" / "init" / "10-roles.sh"
    ).read_text(encoding="utf-8")


def test_the_web_server_trusts_exactly_one_proxy_and_gets_no_env_file(
    services: dict[str, Any],
) -> None:
    web = services["web"]
    env = web["environment"]

    assert "env_file" not in web  # .env.prod holds SECRET_KEY and the database password
    assert env["TRUSTED_PROXY_COUNT"] == "1"  # Caddy, and nothing in front of it
    assert env["PROXY_SHARED_SECRET"].startswith("${PROXY_SHARED_SECRET:?")
    assert (
        env["APP_ORIGIN"] == "${APP_ORIGIN:-https://${SITE_ADDRESS:?set SITE_ADDRESS in .env.prod}}"
    )
    assert env["HSTS_MAX_AGE_SECONDS"] == "${HSTS_MAX_AGE_SECONDS:-300}"  # short until confirmed
    assert env["API_INTERNAL_URL"] == "http://api:8000"
    assert "ports" not in web


def test_every_service_restarts_and_keeps_a_small_log_and_has_a_memory_limit(
    services: dict[str, Any],
) -> None:
    for name, service in services.items():
        # `migrate` is a one-shot: restarting it would run the migrations again after it exited
        assert service["restart"] == ("no" if name == "migrate" else "unless-stopped"), name
        assert service["logging"]["options"] == {"max-size": "10m", "max-file": "3"}, name
        assert str(service["mem_limit"]).endswith("m"), name


def test_the_certificates_survive_a_restart(
    compose: dict[str, Any], services: dict[str, Any]
) -> None:
    assert "caddy_data:/data" in services["caddy"]["volumes"]
    assert {"pgdata", "caddy_data", "caddy_config"} <= set(compose["volumes"])


def test_one_beat_and_the_images_are_built_for_the_model(services: dict[str, Any]) -> None:
    beats = [n for n, s in services.items() if "beat" in " ".join(s.get("command", []))]

    assert beats == ["beat"]
    assert services["api"]["build"]["args"]["EMBEDDING_MODEL_DOWNLOAD"] == "1"


def test_caddy_overwrites_the_forwarded_address_and_strips_the_internal_headers(
    caddyfile: str,
) -> None:
    lines = [line.strip() for line in caddyfile.splitlines()]

    assert "header_up X-Forwarded-For {remote_host}" in lines  # replaces, never appends
    assert "header_up -X-Client-IP" in lines
    assert "header_up -X-Proxy-Secret" in lines
    assert "reverse_proxy web:3000 {" in lines
    assert not [line for line in lines if line.startswith("header_up +")]  # nothing is appended


def test_the_caddyfile_takes_the_name_from_the_environment_and_keeps_no_access_log(
    caddyfile: str,
) -> None:
    lines = [line.strip() for line in caddyfile.splitlines() if not line.strip().startswith("#")]

    assert "{$SITE_ADDRESS} {" in lines
    assert "admin off" in lines
    assert not [line for line in lines if line.startswith("log")]  # no address or URL on disk
    assert "max_size 3MB" in lines
    assert "protocols h1 h2" in lines  # only TCP is published, so no HTTP/3 advertised
    assert not [line for line in lines if line.startswith("http://") or "auto_https off" in line]


def test_the_example_env_file_holds_placeholders_only_and_production_refuses_it() -> None:
    path = ROOT / ".env.prod.example"
    lines = path.read_text(encoding="utf-8").splitlines()
    values = dict(line.split("=", 1) for line in lines if "=" in line and not line.startswith("#"))

    assert [k for k, v in values.items() if v == "REPLACE_ME"] == [
        "SITE_ADDRESS",
        "SECRET_KEY",
        "DB_PASSWORD",
        "OWNER_DB_PASSWORD",
        "APP_DB_PASSWORD",
        "REDIS_PASSWORD",
        "PROXY_SHARED_SECRET",
        "REGISTRATION_ENABLED",
    ]
    assert values["HSTS_MAX_AGE_SECONDS"] == "300"
    assert "GEMINI_API_KEY" not in values and "LLM_PROVIDER" not in values  # pinned in the file
    with pytest.raises(ValidationError):  # the placeholders are refused, so they cannot be used
        Settings(  # type: ignore[call-arg]
            _env_file=path,
            env="production",
            database_url="postgresql+asyncpg://postgres:a-long-random-one@db:5432/jobradar",
            redis_url="redis://:a-long-random-one@redis:6379/0",
        )


def test_git_keeps_the_example_and_ignores_the_real_env_file() -> None:
    ignore = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()

    assert ".env.*" in ignore and ignore.index("!.env.prod.example") > ignore.index(".env.*")


def test_the_image_holds_the_scripts_folder_for_creating_accounts_by_hand() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8").splitlines()

    assert "COPY scripts ./scripts" in dockerfile  # `prod exec api python -m scripts.create_user`
    assert "scripts/" not in (ROOT / ".dockerignore").read_text(encoding="utf-8")


def test_ci_renders_the_production_file_with_the_example_settings() -> None:
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")

    assert (
        "docker compose -f docker-compose.prod.yml --env-file .env.prod config --quiet" in workflow
    )
