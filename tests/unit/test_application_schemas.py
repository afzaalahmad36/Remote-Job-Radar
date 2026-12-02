"""What the application request bodies accept."""

import uuid

import pytest
from pydantic import ValidationError

from app.models.application import MAX_DRAFT_CHARS, MAX_NOTES_CHARS, ApplicationStatus
from app.schemas.application import ApplicationCreate, ApplicationUpdate


def test_a_new_application_starts_shortlisted_by_default() -> None:
    assert ApplicationCreate(job_id=uuid.uuid4()).status is ApplicationStatus.SHORTLISTED


def test_a_new_application_can_start_at_any_status() -> None:
    created = ApplicationCreate(job_id=uuid.uuid4(), status=ApplicationStatus.APPLIED)

    assert created.status is ApplicationStatus.APPLIED


@pytest.mark.parametrize("status", ["new", "sent", "", "SHORTLISTED"])
def test_an_unknown_status_is_refused(status: str) -> None:
    with pytest.raises(ValidationError):
        ApplicationCreate(job_id=uuid.uuid4(), status=status)  # type: ignore[arg-type]


def test_a_body_with_unknown_fields_is_refused() -> None:
    with pytest.raises(ValidationError):
        ApplicationCreate.model_validate({"job_id": str(uuid.uuid4()), "user_id": "x"})
    with pytest.raises(ValidationError):
        ApplicationUpdate.model_validate({"notes": "x", "sent_at": "2026-01-01"})


def test_an_update_must_change_something() -> None:
    with pytest.raises(ValidationError, match="at least one field"):
        ApplicationUpdate()


def test_the_status_cannot_be_set_to_null() -> None:
    with pytest.raises(ValidationError, match="cannot be null"):
        ApplicationUpdate.model_validate({"status": None})


def test_only_the_fields_that_were_sent_are_marked_as_sent() -> None:
    update = ApplicationUpdate(notes="hello")

    assert update.model_fields_set == {"notes"}


def test_null_or_blank_text_clears_the_field_but_still_counts_as_sent() -> None:
    for value in (None, "", "  \n "):
        update = ApplicationUpdate.model_validate({"notes": value, "email_draft": value})

        assert (update.notes, update.email_draft) == (None, None)
        assert update.model_fields_set == {"notes", "email_draft"}


def test_the_text_is_kept_as_written() -> None:
    update = ApplicationUpdate(notes="  line one\nline two  ")

    assert update.notes == "  line one\nline two  "


def test_the_limits_are_the_ones_the_database_checks() -> None:
    ApplicationUpdate(notes="n" * MAX_NOTES_CHARS, email_draft="d" * MAX_DRAFT_CHARS)

    with pytest.raises(ValidationError):
        ApplicationUpdate(notes="n" * (MAX_NOTES_CHARS + 1))
    with pytest.raises(ValidationError):
        ApplicationUpdate(email_draft="d" * (MAX_DRAFT_CHARS + 1))
