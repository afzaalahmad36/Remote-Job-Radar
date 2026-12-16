import ipaddress
import re
from email.utils import parseaddr
from functools import lru_cache
from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

from app.core.quotas import (
    DEFAULT_MAX_APPLICATIONS,
    DEFAULT_MAX_JOBS,
    DEFAULT_MAX_SOURCES,
    Quotas,
)
from app.email.base import is_plain_address

MIN_PRODUCTION_SECRET_LENGTH = 32
# The passwords of the examples in this repo (docker-compose.yml, .env.example).
DEFAULT_DATABASE_PASSWORDS = frozenset({"postgres", "change-me"})
# Printable ASCII without spaces, so it travels in a header unchanged.
PROXY_SECRET_PATTERN = r"[!-~]{32,}"
MAX_LLM_REQUEST_TIMEOUT_SECONDS = 25.0  # see app/extraction/limits.py for why it is capped


class Settings(BaseSettings):
    """Application settings, read from environment variables (and a local `.env` file).

    pydantic-settings matches each field to the env var of the same name, case-insensitively
    (`database_url` <- `DATABASE_URL`), converts it to the declared type and raises a
    `ValidationError` at startup if a required one is missing. Fields without a default are
    required, so no secret or URL is ever hard-coded here.
    """

    # hide_input_in_errors: a failed validation must not print the submitted values, which here
    # include SECRET_KEY and the database URL (with its password) in startup logs.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    env: Literal["development", "test", "production"] = "development"
    database_url: str
    # Only for running migrations (alembic): a role that may change the schema, so the running
    # application's DATABASE_URL can be one that may not. Empty: migrations use DATABASE_URL.
    migration_database_url: str = ""
    redis_url: str
    # SecretStr hides the value in repr() and logs; call .get_secret_value() to read it.
    secret_key: SecretStr
    # Comma-separated list, e.g. "http://localhost:3000,https://app.example.com".
    cors_origins: str = ""
    # Whether POST /auth/register creates accounts. Unset means open everywhere except production,
    # where a value must be chosen on purpose (a public site should not open sign-up by default).
    registration_enabled: bool | None = None

    access_token_expire_minutes: int = Field(default=30, gt=0)
    refresh_token_expire_days: int = Field(default=7, gt=0)
    # Max requests per client IP and auth endpoint within the window.
    auth_rate_limit_attempts: int = Field(default=10, gt=0)
    auth_rate_limit_window_seconds: int = Field(default=60, gt=0)
    # Lets the web app's server say which address a visitor came from, for the per-address auth
    # limit (app/core/client_address.py). Empty: the connection's own address is always used.
    proxy_shared_secret: SecretStr = SecretStr("")
    # Max failed sign-ins per account (email) within the window, from any address. Generous on
    # purpose: anyone who knows an email can use it up and block that sign-in for the window.
    login_failure_limit_attempts: int = Field(default=30, gt=0)
    login_failure_limit_window_seconds: int = Field(default=900, gt=0)
    # How often Celery beat syncs every active source. At least 5 minutes: shorter than that
    # hammers the feeds' servers (and risks getting us blocked) for no real benefit.
    ingest_interval_minutes: int = Field(default=30, ge=5)
    # How many tasks one Celery worker runs at once (its prefork processes). docker-compose passes
    # this to `--concurrency`; a worker started by hand picks it up from the Celery config.
    celery_worker_concurrency: int = Field(default=2, ge=1, le=16)
    # Max manual source syncs per user within the window (each one makes outbound requests).
    sync_rate_limit_attempts: int = Field(default=10, gt=0)
    sync_rate_limit_window_seconds: int = Field(default=60, gt=0)

    # --- What one user may own, and how often one may write (docs/API_EXAMPLES.md) ---------------
    # A source is fetched every INGEST_INTERVAL_MINUTES, so each one costs the workers real time.
    max_sources_per_user: int = Field(default=DEFAULT_MAX_SOURCES, ge=1)
    max_applications_per_user: int = Field(default=DEFAULT_MAX_APPLICATIONS, ge=1)
    # Posts stored from all of a user's sources. At the limit new posts are not stored (a notice
    # shows on the source); nothing is deleted. A little over it is possible: two of the user's
    # sources can be fetched at the same moment.
    max_jobs_per_user: int = Field(default=DEFAULT_MAX_JOBS, ge=1)
    # Writes of one user to sources, applications, preferences and skills (syncs, extraction
    # retries, re-scores and CV uploads have buckets of their own).
    write_rate_limit_attempts: int = Field(default=60, gt=0)
    write_rate_limit_window_seconds: int = Field(default=60, gt=0)

    # --- Email (all optional: with the defaults nothing is ever sent) -----------------------
    # "none" sends nothing. "smtp" sends through the server below. "console" writes each email to
    # the log, for development only (it would put working links in a production log, so it is
    # refused there).
    email_provider: Literal["none", "smtp", "console"] = "none"
    # `address@example.com` or `Name <address@example.com>`. The domain needs SPF and DKIM set up at
    # its DNS, or mail from it lands in spam.
    email_from: str = ""
    # The address the dashboard is opened at, such as https://jobs.example.com, no path. Links in
    # emails are built from this, never from a request's Host header (which a visitor controls).
    public_app_url: str = ""
    smtp_host: str = ""
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str = ""
    smtp_password: SecretStr = SecretStr("")
    # starttls: port 587, upgraded to TLS. tls: port 465, TLS from the start. none: clear text, for
    # a server on this machine only (refused in production).
    smtp_tls: Literal["starttls", "tls", "none"] = "starttls"
    smtp_timeout_seconds: float = Field(default=10.0, gt=0, le=30.0)
    # Emails sent in one UTC day, all kinds together. A free plan has a daily limit of its own, and
    # a burst of resets would harm the sender's reputation. Over it, emails are dropped and one
    # warning is logged (the request that asked still succeeds).
    email_daily_cap: int = Field(default=200, ge=1)
    # Emails about ONE address: confirmation, reset and "someone tried to sign up". Without this a
    # stranger could fill a victim's inbox. Over it the answer is 429, the same for any address.
    # Whoever knows an address can use it up and delay that person's own reset for the window
    # (the same accepted cost as the failed-sign-in limit).
    email_request_limit_attempts: int = Field(default=3, gt=0)
    email_request_limit_window_seconds: int = Field(default=3600, gt=0)

    # --- LLM extraction (all optional: with the defaults nothing ever calls a provider) ---------
    # "none" = rules only. "fake" is for local development and is refused in production.
    # "ollama" is a reserved name: its adapter is not written yet.
    llm_provider: Literal["none", "gemini", "ollama", "fake"] = "none"
    # The kill switch. Off by default: turning a provider on is always a deliberate act.
    llm_extraction_enabled: bool = False
    # No default on purpose: model names change, so they live in the environment, not in code.
    llm_model_extraction: str = ""
    gemini_api_key: SecretStr = SecretStr("")
    # The public endpoint; a setting only so the host is not hard-coded in the adapter.
    gemini_base_url: str = "https://generativelanguage.googleapis.com"
    # How much the model "thinks" before answering; more thinking is slower. "" leaves the field
    # out (the model's own default, which is medium on gemini-3.8-flash and made the first real
    # request time out). gemini-3.8-flash accepts low | medium | high and rejects "minimal", so
    # that value is not allowed here: a bad value fails at startup, not at the first request.
    gemini_thinking_level: Literal["", "low", "medium", "high"] = "low"
    # Timeout of ONE provider request. The cap keeps a whole extraction (at most two requests)
    # inside the Celery time limits: see app/extraction/limits.py.
    llm_request_timeout_seconds: float = Field(
        default=20.0, gt=0, le=MAX_LLM_REQUEST_TIMEOUT_SECONDS
    )
    # Includes the model's thinking tokens: too small a value cuts the answer off (status
    # "incomplete") even when the JSON itself is short.
    llm_max_output_tokens: int = Field(default=2048, ge=256, le=8192)
    # Characters of a post sent to a provider (longer posts keep their start and end).
    llm_max_input_chars: int = Field(default=12_000, ge=1_000, le=20_000)
    # A post shorter than this is not sent to a provider: it is a headline or a stub, and a model
    # cannot invent what the text does not say. 0 turns the gate off. 500 is based on 55 real
    # posts: every stub was 172-268 characters, every real post at least 1,945.
    llm_min_post_chars: int = Field(default=500, ge=0, le=5_000)
    # Budgets counted in provider REQUESTS, sized for a free tier. Limits depend on the model and
    # on the project, so read your own in the provider's console and change these deliberately;
    # nothing here is tied to one model. For reference, gemini-3.5-flash-lite showed 15 requests
    # per minute and 500 per day on the free tier; the defaults stay well below that.
    llm_daily_request_cap_per_user: int = Field(default=100, ge=0)
    llm_daily_request_cap_global: int = Field(default=150, ge=0)
    llm_requests_per_minute: int = Field(default=5, ge=1)
    # After this many days a job that still waits for the LLM keeps its rules data and is skipped.
    llm_enrichment_give_up_days: int = Field(default=7, ge=1)

    # --- CV upload (Phase 4). A CV is personal data: it never reaches a hosted provider -----------
    # Hard caps on what one upload may be. They bound memory and CPU for untrusted files.
    cv_max_file_bytes: int = Field(default=2 * 1024 * 1024, ge=1_024, le=10 * 1024 * 1024)
    # Checked from the PDF's page tree BEFORE any text is extracted.
    cv_max_pages: int = Field(default=10, ge=1, le=50)
    # Characters of text kept (after cleaning). A longer CV is refused, never silently cut.
    cv_max_chars: int = Field(default=30_000, ge=1_000, le=200_000)
    # Hard time limit for reading one PDF in its own process; on expiry the process is killed.
    cv_pdf_timeout_seconds: float = Field(default=10.0, gt=0, le=60.0)
    # Address-space limit (MB) of the PDF-reading process, applied with setrlimit(RLIMIT_AS) on
    # Linux. Not enforced on Windows, and macOS ignores it, so only Linux (Docker) is protected.
    cv_pdf_memory_limit_mb: int = Field(default=512, ge=128, le=4096)
    # Max CV uploads per user within the window (each one may start a PDF-reading process).
    cv_rate_limit_attempts: int = Field(default=5, gt=0)
    cv_rate_limit_window_seconds: int = Field(default=60, gt=0)

    # --- Embeddings (Phase 4). Vectors are computed on this machine; no text leaves it ----------
    # "none" computes nothing (the default). "fastembed" runs the model below with onnxruntime in
    # the `worker-embed` service. "fake" gives deterministic test vectors and is refused in
    # production.
    embedding_provider: Literal["none", "fastembed", "fake"] = "none"
    # The model's name as fastembed knows it. The `vector(384)` columns fix the dimension: a model
    # with another dimension needs a migration, not just a new name.
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    # The exact Hugging Face revision (commit) of the weights. fastembed maps the name above to the
    # repo `Qdrant/bge-small-en-v1.5-onnx-Q` (int8); this is that repo's commit. The Dockerfile
    # downloads exactly this revision, the runtime loads exactly this folder (never the network),
    # and `embedding_model@revision` is stored with every vector, so vectors of different weights
    # are never mixed. Keep it equal to the Dockerfile's EMBEDDING_MODEL_REVISION (a test checks).
    embedding_model_revision: str = "aa8f8b060edb00e03bfdd08813a2949946c8ba55"
    # Where the weights are (fastembed's cache layout). The image puts them in /models.
    embedding_cache_dir: str = "/models"

    @field_validator("email_provider", mode="before")
    @classmethod
    def _blank_email_provider_means_none(cls, value: object) -> object:
        """A bare `EMAIL_PROVIDER=` is "off"."""
        return "none" if isinstance(value, str) and not value.strip() else value

    @model_validator(mode="after")
    def _check_email_settings(self) -> Self:
        if self.email_provider == "none":
            return self
        if self.email_provider == "console" and self.env == "production":
            raise ValueError("EMAIL_PROVIDER=console is not allowed in production")
        address = parseaddr(self.email_from)[1]
        if not is_plain_address(address) or any(ord(ch) < 32 for ch in self.email_from):
            raise ValueError("EMAIL_FROM must be an address, or `Name <address>`")
        _check_public_app_url(self.public_app_url, production=self.env == "production")
        if self.email_provider != "smtp":
            return self
        if not self.smtp_host.strip():
            raise ValueError("EMAIL_PROVIDER=smtp needs SMTP_HOST")
        if bool(self.smtp_username) != bool(self.smtp_password.get_secret_value()):
            raise ValueError("SMTP_USERNAME and SMTP_PASSWORD go together: set both or neither")
        if self.smtp_tls == "none" and self.env == "production":
            raise ValueError(
                "SMTP_TLS=none sends passwords and mail in clear text: not in production"
            )
        return self

    @field_validator("proxy_shared_secret")
    @classmethod
    def _check_proxy_secret(cls, value: SecretStr) -> SecretStr:
        secret = value.get_secret_value()
        if secret and not re.fullmatch(PROXY_SECRET_PATTERN, secret):
            raise ValueError("PROXY_SHARED_SECRET must be at least 32 characters, without spaces")
        return value

    @field_validator("registration_enabled", mode="before")
    @classmethod
    def _blank_registration_means_unset(cls, value: object) -> object:
        """A bare `REGISTRATION_ENABLED=` (as in `.env.example`) is "not chosen", not an error."""
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("embedding_provider", mode="before")
    @classmethod
    def _blank_provider_means_none(cls, value: object) -> object:
        """Earlier copies of `.env.example` have a bare `EMBEDDING_PROVIDER=`: that is "off"."""
        return "none" if isinstance(value, str) and not value.strip() else value

    @model_validator(mode="after")
    def _check_embedding_settings(self) -> Self:
        if self.embedding_provider == "fake" and self.env == "production":
            raise ValueError("EMBEDDING_PROVIDER=fake is not allowed in production")
        if self.embedding_provider == "fastembed" and not re.fullmatch(
            r"[0-9a-f]{40}", self.embedding_model_revision
        ):
            raise ValueError("EMBEDDING_MODEL_REVISION must be a 40-character commit hash")
        return self

    @property
    def embedding_model_id(self) -> str:
        """What is stored in `embedding_model` next to every vector: the name and the revision."""
        return f"{self.embedding_model}@{self.embedding_model_revision}"

    # Job scoring (docs/MATCHING.md). The defaults were fixed before any scoring test or evaluation:
    # the floor and the ceiling are the P50 and P99 of the cosine similarity of random pairs of
    # stored jobs (scripts/calibrate_similarity.py). Changing any of these re-scores every match
    # (they are part of each match's inputs_hash); a change of the formula bumps SCORER_VERSION.
    match_weight_skills: float = Field(default=0.6, ge=0.0, le=1.0)
    match_weight_embedding: float = Field(default=0.4, ge=0.0, le=1.0)
    match_similarity_floor: float = Field(default=0.715, ge=-1.0, le=1.0)
    match_similarity_ceiling: float = Field(default=0.86, ge=-1.0, le=1.0)
    # A job that fails a hard filter keeps its place but its score cannot exceed this.
    match_failed_filter_cap: int = Field(default=30, ge=0, le=100)
    # How many nearest jobs (by cosine distance) one scoring run looks at.
    match_candidates: int = Field(default=200, ge=1, le=1_000)

    @model_validator(mode="after")
    def _check_match_settings(self) -> Self:
        if abs(self.match_weight_skills + self.match_weight_embedding - 1.0) > 1e-6:
            raise ValueError("MATCH_WEIGHT_SKILLS and MATCH_WEIGHT_EMBEDDING must add up to 1")
        if self.match_similarity_floor >= self.match_similarity_ceiling:
            raise ValueError("MATCH_SIMILARITY_FLOOR must be smaller than MATCH_SIMILARITY_CEILING")
        return self

    @model_validator(mode="after")
    def _check_llm_settings(self) -> Self:
        if self.llm_provider == "fake" and self.env == "production":
            raise ValueError("LLM_PROVIDER=fake is not allowed in production")
        if self.llm_provider == "gemini" and not self.gemini_base_url.startswith("https://"):
            raise ValueError("GEMINI_BASE_URL must start with https://")
        if self.llm_min_post_chars >= self.llm_max_input_chars:
            raise ValueError("LLM_MIN_POST_CHARS must be smaller than LLM_MAX_INPUT_CHARS")
        if self.llm_extraction_enabled:
            if self.llm_provider == "none":
                raise ValueError("LLM_EXTRACTION_ENABLED needs LLM_PROVIDER to be set")
            if not self.llm_model_extraction.strip():
                raise ValueError("LLM_EXTRACTION_ENABLED needs LLM_MODEL_EXTRACTION")
            if self.llm_provider == "gemini" and not self.gemini_api_key.get_secret_value():
                raise ValueError("LLM_PROVIDER=gemini needs GEMINI_API_KEY")
        return self

    @model_validator(mode="after")
    def _reject_the_default_database_password_in_production(self) -> Self:
        if self.env != "production":
            return self
        try:
            url = make_url(self.database_url)
        except (ArgumentError, ValueError):  # their messages can quote the URL, password included
            raise ValueError("DATABASE_URL is not a valid database URL") from None
        passwords = {url.password, url.query.get("password")}  # a driver accepts either place
        if passwords & DEFAULT_DATABASE_PASSWORDS:
            raise ValueError("DATABASE_URL must not use an example password in production")
        if self.migration_database_url:
            try:
                migration_url = make_url(self.migration_database_url)
            except (ArgumentError, ValueError):
                raise ValueError("MIGRATION_DATABASE_URL is not a valid database URL") from None
            migration_passwords = {migration_url.password, migration_url.query.get("password")}
            if migration_passwords & DEFAULT_DATABASE_PASSWORDS:
                raise ValueError(
                    "MIGRATION_DATABASE_URL must not use an example password in production"
                )
        return self

    @model_validator(mode="after")
    def _reject_open_cors_origins_in_production(self) -> Self:
        """The dashboard needs no CORS at all (its server calls the API), so empty is fine."""
        if self.env == "production" and any(
            "*" in origin or not origin.startswith("https://") for origin in self.cors_origins_list
        ):
            raise ValueError("CORS_ORIGINS may only list exact https:// origins in production")
        return self

    @model_validator(mode="after")
    def _require_a_registration_choice_in_production(self) -> Self:
        if self.env == "production" and self.registration_enabled is None:
            raise ValueError("REGISTRATION_ENABLED must be set to true or false in production")
        return self

    @model_validator(mode="after")
    def _reject_weak_secret_key_in_production(self) -> Self:
        """A model validator runs after all fields are parsed, so it can compare several."""
        if self.env == "production":
            key = self.secret_key.get_secret_value()
            if key.lower() == "change-me":
                raise ValueError("SECRET_KEY must not be the placeholder 'change-me' in production")
            if len(key) < MIN_PRODUCTION_SECRET_LENGTH:
                raise ValueError(
                    f"SECRET_KEY must be at least {MIN_PRODUCTION_SECRET_LENGTH} characters "
                    "in production"
                )
        return self

    @property
    def quotas(self) -> Quotas:
        return Quotas(
            max_sources=self.max_sources_per_user,
            max_applications=self.max_applications_per_user,
            max_jobs=self.max_jobs_per_user,
        )

    @property
    def schema_database_url(self) -> str:
        """Where `alembic` connects: the migration role if one is set, else DATABASE_URL."""
        return self.migration_database_url or self.database_url

    @property
    def email_enabled(self) -> bool:
        """Can this server send account emails? When it can, sign-up needs a confirmed address and
        sign-in refuses an unconfirmed one. When it cannot, accounts are made already confirmed."""
        return self.email_provider != "none"

    @property
    def registration_open(self) -> bool:
        """Open unless switched off (unset is open; production refuses to start unset)."""
        return self.registration_enabled is not False

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


def _check_public_app_url(value: str, *, production: bool) -> None:
    """PUBLIC_APP_URL must be exactly an origin: it is put in front of a path and a token."""
    try:
        parts = urlsplit(value)
        host = parts.hostname or ""
        parts.port  # noqa: B018  (raises ValueError for a malformed port)
    except ValueError:
        raise ValueError("PUBLIC_APP_URL is not a valid address") from None
    if parts.scheme not in ("http", "https") or not host:
        raise ValueError("PUBLIC_APP_URL must look like https://jobs.example.com")
    if (
        parts.username
        or parts.password
        or parts.path not in ("", "/")
        or parts.query
        or parts.fragment
    ):
        raise ValueError("PUBLIC_APP_URL must be an origin only: no path, query or credentials")
    if parts.scheme == "http" and (production or not _is_loopback(host)):
        raise ValueError(
            "PUBLIC_APP_URL must use https (http is for this machine, outside production)"
        )


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


@lru_cache
def get_settings() -> Settings:
    """Return the settings, built once per process (lru_cache memoizes the first call)."""
    return Settings()  # type: ignore[call-arg]  # required fields are filled from the environment
