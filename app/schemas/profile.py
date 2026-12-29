"""The user's details for job forms. Every error message here is a fixed sentence: a 422 must not
repeat what the user typed."""

import unicodedata
from datetime import datetime
from typing import Annotated, Any
from urllib.parse import urlsplit

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    field_validator,
    validate_email,
)
from pydantic_core import PydanticCustomError

from app.cv.skills import MAX_SKILL_CHARS, SkillError, normalize_skills
from app.models.application_profile import (
    MAX_EMAIL_CHARS,
    MAX_INTRODUCTION_CHARS,
    MAX_LINE_CHARS,
    MAX_LINK_CHARS,
    MAX_PHONE_CHARS,
    MAX_PROJECT_DESCRIPTION_CHARS,
    MAX_PROJECT_NAME_CHARS,
    MAX_PROJECT_SKILLS,
    MAX_PROJECTS,
)


def _printable(text: str) -> str:
    """Without control characters (Postgres refuses NUL), line breaks kept."""
    return "".join(ch for ch in text if ch == "\n" or unicodedata.category(ch) != "Cc")


# "Before" validators see the raw input, so they pass on anything that is not text for Pydantic to
# refuse. Running first means the length limit counts what would be stored.
def _one_line(value: Any) -> Any:
    return _printable(" ".join(value.split())) or None if isinstance(value, str) else value


def _one_line_text(value: Any) -> Any:
    """As `_one_line` for a required field: blank stays "", so the message says it is too short."""
    return _one_line(value) or "" if isinstance(value, str) else value


def _paragraphs(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    return _printable(value.replace("\r\n", "\n").replace("\r", "\n")).strip() or None


def _with_scheme(value: Any) -> Any:
    """People write "linkedin.com/in/me"; a form wants the whole address."""
    value = _one_line(value)
    return f"https://{value}" if isinstance(value, str) and "://" not in value else value


def _is_link(value: str) -> str:
    try:
        parts = urlsplit(value)
        _ = parts.port  # reading it is what checks it
    except ValueError:
        raise ValueError("Enter a web address such as https://example.com.") from None
    host = parts.hostname or ""
    if (
        parts.scheme not in ("http", "https")
        or "." not in host.strip(".")
        or "@" in parts.netloc
        or " " in value
    ):
        raise ValueError("Enter a web address such as https://example.com.")
    return value


def _is_email(value: str) -> str:
    try:
        return validate_email(value)[1]
    except PydanticCustomError:
        raise ValueError("Enter an email address such as name@example.com.") from None


Line = Annotated[str, Field(max_length=MAX_LINE_CHARS)]
Phone = Annotated[str, Field(max_length=MAX_PHONE_CHARS)]
Email = Annotated[str, Field(max_length=MAX_EMAIL_CHARS), AfterValidator(_is_email)]
Link = Annotated[str, Field(max_length=MAX_LINK_CHARS), AfterValidator(_is_link)]
Paragraphs = Annotated[str, Field(max_length=MAX_INTRODUCTION_CHARS)]

OneLine = BeforeValidator(_one_line)
OneLineText = BeforeValidator(_one_line_text)
AsLink = BeforeValidator(_with_scheme)


class ProjectWrite(BaseModel):
    """Something the user built, in their own words. An email draft may quote it as it is."""

    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, Field(min_length=1, max_length=MAX_PROJECT_NAME_CHARS), OneLineText]
    description: Annotated[
        str, Field(min_length=1, max_length=MAX_PROJECT_DESCRIPTION_CHARS), OneLineText
    ]
    # Blanks and duplicates are dropped before the real limit is applied.
    skills: list[str] = Field(default_factory=list, max_length=MAX_PROJECT_SKILLS * 2)
    url: Annotated[Link | None, AsLink] = None

    @field_validator("skills")
    @classmethod
    def _clean_skills(cls, skills: list[str]) -> list[str]:
        """Spelled as the CV's skills are, so a project and a job's stack can be compared."""
        try:
            cleaned = normalize_skills(skills)
        except SkillError:
            raise ValueError(f"A skill must be at most {MAX_SKILL_CHARS} characters.") from None
        if len(cleaned) > MAX_PROJECT_SKILLS:
            raise ValueError(f"A project can name at most {MAX_PROJECT_SKILLS} skills.")
        return cleaned


class ProfileWrite(BaseModel):
    """All the details as one document: saving replaces what was stored, and a field left out,
    null or blank is cleared. The exception is `projects`: left out, the saved ones stay; an empty
    list deletes them."""

    model_config = ConfigDict(extra="forbid")

    full_name: Annotated[Line | None, OneLine] = None
    email: Annotated[Email | None, OneLine] = None
    phone: Annotated[Phone | None, OneLine] = None
    location: Annotated[Line | None, OneLine] = None
    linkedin_url: Annotated[Link | None, AsLink] = None
    github_url: Annotated[Link | None, AsLink] = None
    portfolio_url: Annotated[Link | None, AsLink] = None
    introduction: Annotated[Paragraphs | None, BeforeValidator(_paragraphs)] = None
    notice_period: Annotated[Line | None, OneLine] = None
    salary_expectation: Annotated[Line | None, OneLine] = None
    work_permit: Annotated[Line | None, OneLine] = None
    projects: list[ProjectWrite] = Field(default_factory=list, max_length=MAX_PROJECTS)


class ProjectRead(BaseModel):
    name: str
    description: str
    skills: list[str]
    url: str | None


class ProfileRead(BaseModel):
    """The caller's saved details; before the first save every field is null and `projects` is
    empty."""

    model_config = ConfigDict(from_attributes=True)

    full_name: str | None = None
    email: str | None = None
    phone: str | None = None
    location: str | None = None
    linkedin_url: str | None = None
    github_url: str | None = None
    portfolio_url: str | None = None
    introduction: str | None = None
    notice_period: str | None = None
    salary_expectation: str | None = None
    work_permit: str | None = None
    projects: list[ProjectRead] = Field(default_factory=list)
    updated_at: datetime | None = None  # null until the user saves
