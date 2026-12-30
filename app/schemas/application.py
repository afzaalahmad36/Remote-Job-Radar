"""What the application endpoints take and return.

The notes and the draft are the user's own words (personal data): they appear only in the detail
of one application, never in a list, so a board of 100 cards does not carry 100 drafts. The job is
shown with its public post fields, never its full text.
"""

import uuid
from datetime import date, datetime
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.application import MAX_DRAFT_CHARS, MAX_NOTES_CHARS, ApplicationStatus
from app.schemas.match import MatchJobOut
from app.schemas.pagination import Page


class ApplicationCreate(BaseModel):
    """Start tracking one of your jobs. A job nobody tracks yet is "new", so the first status is
    shortlisted unless you say otherwise (for example, you already applied)."""

    model_config = ConfigDict(extra="forbid")

    job_id: uuid.UUID
    status: ApplicationStatus = ApplicationStatus.SHORTLISTED


class ApplicationUpdate(BaseModel):
    """Change an application. Only the fields you send change; `notes` or `email_draft` set to
    null (or blank) clears it. Any status may move to any other: a rejection can come at any
    stage, and a mistake can be undone. A new status also sets `follow_up_on` (a week from now
    for applied, else null) unless you send one; null on its own removes the reminder."""

    model_config = ConfigDict(extra="forbid")

    status: ApplicationStatus | None = None
    notes: str | None = Field(default=None, max_length=MAX_NOTES_CHARS)
    email_draft: str | None = Field(default=None, max_length=MAX_DRAFT_CHARS)
    follow_up_on: date | None = None

    @field_validator("notes", "email_draft")
    @classmethod
    def _blank_is_cleared(cls, value: str | None) -> str | None:
        return value if value and value.strip() else None

    @model_validator(mode="after")
    def _something_to_change(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("Send at least one field to change.")
        if "status" in self.model_fields_set and self.status is None:
            raise ValueError("The status cannot be null.")
        return self


class ApplicationSnapshotOut(BaseModel):
    """The copy of the job the application keeps. It is all that is left once `job` is null."""

    title: str | None
    company: str | None
    apply_url: str | None
    apply_email: str | None
    source_name: str | None  # the feed the post came from
    post_url: str | None  # the original post's web page, when the feed gave one


class ApplicationOut(BaseModel):
    """One card of the board: no notes and no draft, only whether they exist."""

    id: uuid.UUID
    status: ApplicationStatus
    job: MatchJobOut | None  # null once the post was deleted (with its feed)
    snapshot: ApplicationSnapshotOut  # may lag behind `job` while that exists: prefer `job`
    score: int | None  # your match score for the job, or null when it has none
    has_notes: bool
    has_draft: bool
    follow_up_on: date | None  # the day to follow up, or null for no reminder
    created_at: datetime
    updated_at: datetime


class StatusCountsOut(BaseModel):
    """How many applications the user has in each status, whatever the list was filtered by."""

    shortlisted: int
    applied: int
    replied: int
    interview: int
    offer: int
    rejected: int


class ApplicationPage(Page[ApplicationOut]):
    counts: StatusCountsOut


class ApplicationEventOut(BaseModel):
    from_status: ApplicationStatus | None  # null: tracking started
    to_status: ApplicationStatus
    created_at: datetime


class ApplicationDetailOut(ApplicationOut):
    """One application with its notes, its draft and its history, oldest event first."""

    notes: str | None
    email_draft: str | None
    events: list[ApplicationEventOut]


class DraftOut(BaseModel):
    """A drafted email for you to edit. It is not stored: copy what you keep into `email_draft`.
    `mailto` is a link that opens your mail program, or null when the post gives no apply email."""

    subject: str
    body: str
    mailto: str | None
