"""Import every model here so `Base.metadata` knows all tables (Alembic relies on this)."""

from app.models.application import Application, ApplicationEvent, ApplicationStatus
from app.models.application_profile import ApplicationProfile
from app.models.cv import Cv, CvFormat
from app.models.email_token import EmailToken, EmailTokenPurpose
from app.models.job import (
    ExtractionMethod,
    ExtractionStatus,
    Job,
    LlmEnrichment,
    RemotePolicy,
    SalaryPeriod,
    Seniority,
)
from app.models.job_match import JobMatch
from app.models.llm_usage import LlmUsageEntry
from app.models.match_status import MatchStatus
from app.models.preferences import JobPreferences
from app.models.refresh_token import RefreshToken
from app.models.source import Source, SourceType
from app.models.user import User

__all__ = [
    "Application",
    "ApplicationEvent",
    "ApplicationProfile",
    "ApplicationStatus",
    "Cv",
    "CvFormat",
    "EmailToken",
    "EmailTokenPurpose",
    "ExtractionMethod",
    "ExtractionStatus",
    "Job",
    "JobMatch",
    "JobPreferences",
    "LlmEnrichment",
    "LlmUsageEntry",
    "MatchStatus",
    "RefreshToken",
    "RemotePolicy",
    "SalaryPeriod",
    "Seniority",
    "Source",
    "SourceType",
    "User",
]
