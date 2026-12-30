"""The application endpoints: tracking, the board's list, notes and moves, and what is never shown.

The API runs on the rollback-per-test session. A user is signed in through the real auth routes;
their jobs are added straight to the database, because ingestion is not what is tested here.
"""

import logging
import uuid
from datetime import date
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Source, User
from app.models.application import MAX_DRAFT_CHARS, MAX_NOTES_CHARS
from app.schemas.application import (
    ApplicationDetailOut,
    ApplicationEventOut,
    ApplicationOut,
    ApplicationPage,
    ApplicationSnapshotOut,
    StatusCountsOut,
)
from app.schemas.match import MatchJobOut
from app.services import application_service
from tests.auth_helpers import auth_headers
from tests.integration.test_match_service import add_job

APPLICATIONS = "/api/v1/applications"
POST = "Hiring a Python developer to build our API. " * 3
CANARY = "CANARY-9f3c1e-notes"


async def signed_in(
    client: AsyncClient, session: AsyncSession, email: str = "tracker@example.com"
) -> tuple[dict[str, str], uuid.UUID]:
    headers = await auth_headers(client, email)
    user_id = await session.scalar(select(User.id).where(User.email == email))
    assert user_id is not None
    return headers, user_id


async def new_job(session: AsyncSession, user_id: uuid.UUID) -> uuid.UUID:
    return (await add_job(session, user_id, body=POST, stack=["Python"])).id


async def track(
    client: AsyncClient, headers: dict[str, str], job_id: uuid.UUID, **body: Any
) -> dict[str, Any]:
    response = await client.post(
        APPLICATIONS, headers=headers, json={"job_id": str(job_id), **body}
    )
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


# --- who may call -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", ""),
        ("GET", ""),
        ("GET", f"/{uuid.uuid4()}"),
        ("PATCH", f"/{uuid.uuid4()}"),
        ("DELETE", f"/{uuid.uuid4()}"),
    ],
)
async def test_every_endpoint_needs_a_login(db_client: AsyncClient, method: str, path: str) -> None:
    response = await db_client.request(method, f"{APPLICATIONS}{path}")

    assert response.status_code == 401
    assert response.json()["code"] == "authentication_failed"


# --- tracking a job -----------------------------------------------------------------------------


async def test_tracking_a_job_creates_a_shortlisted_application_with_its_first_event(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, user_id = await signed_in(db_client, db_session)
    job_id = await new_job(db_session, user_id)

    created = await track(db_client, headers, job_id)

    assert created["status"] == "shortlisted"
    assert created["job"]["id"] == str(job_id)
    assert created["score"] is None
    assert (created["notes"], created["email_draft"]) == (None, None)
    assert (created["has_notes"], created["has_draft"]) == (False, False)
    assert [(e["from_status"], e["to_status"]) for e in created["events"]] == [
        (None, "shortlisted")
    ]


async def test_a_job_can_be_tracked_as_already_applied(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, user_id = await signed_in(db_client, db_session)

    created = await track(db_client, headers, await new_job(db_session, user_id), status="applied")

    assert created["status"] == "applied"


async def test_tracking_the_same_job_twice_is_a_conflict_that_names_the_application(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, user_id = await signed_in(db_client, db_session)
    job_id = await new_job(db_session, user_id)
    first = await track(db_client, headers, job_id)

    second = await db_client.post(APPLICATIONS, headers=headers, json={"job_id": str(job_id)})

    assert second.status_code == 409
    assert second.json() == {
        "detail": "You already track this job.",
        "code": "already_tracked",
        "application_id": first["id"],
    }
    listed = (await db_client.get(APPLICATIONS, headers=headers)).json()
    assert listed["total"] == 1


async def test_a_job_of_another_user_and_a_missing_job_are_the_same_404(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, _ = await signed_in(db_client, db_session)
    _, other_id = await signed_in(db_client, db_session, "other@example.com")
    others_job = await new_job(db_session, other_id)

    answers = [
        await db_client.post(APPLICATIONS, headers=headers, json={"job_id": str(job_id)})
        for job_id in (others_job, uuid.uuid4())
    ]

    assert [a.status_code for a in answers] == [404, 404]
    assert (
        answers[0].json() == answers[1].json() == {"detail": "Job not found", "code": "not_found"}
    )


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"job_id": "not-a-uuid"},
        {"job_id": str(uuid.uuid4()), "status": "new"},
        {"job_id": str(uuid.uuid4()), "user_id": str(uuid.uuid4())},
    ],
)
async def test_a_bad_body_is_a_422(
    db_client: AsyncClient, db_session: AsyncSession, body: dict[str, Any]
) -> None:
    headers, _ = await signed_in(db_client, db_session)

    response = await db_client.post(APPLICATIONS, headers=headers, json=body)

    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"


# --- the board's list ---------------------------------------------------------------------------


async def test_the_list_pages_filters_and_counts(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, user_id = await signed_in(db_client, db_session)
    for status in ("shortlisted", "shortlisted", "applied", "offer"):
        await track(db_client, headers, await new_job(db_session, user_id), status=status)

    everything = (await db_client.get(APPLICATIONS, headers=headers)).json()
    shortlisted = (
        await db_client.get(f"{APPLICATIONS}?status=shortlisted&limit=1", headers=headers)
    ).json()

    assert everything["total"] == 4 and len(everything["items"]) == 4
    assert everything["counts"] == {
        "shortlisted": 2,
        "applied": 1,
        "replied": 0,
        "interview": 0,
        "offer": 1,
        "rejected": 0,
    }
    assert shortlisted["total"] == 2 and len(shortlisted["items"]) == 1
    assert (shortlisted["limit"], shortlisted["offset"]) == (1, 0)
    assert shortlisted["counts"] == everything["counts"]  # the counts ignore the filter


@pytest.mark.parametrize(
    "query", ["status=new", "limit=0", "limit=101", "offset=-1", "due_by=soon"]
)
async def test_a_bad_query_is_a_422(
    db_client: AsyncClient, db_session: AsyncSession, query: str
) -> None:
    headers, _ = await signed_in(db_client, db_session)

    response = await db_client.get(f"{APPLICATIONS}?{query}", headers=headers)

    assert response.status_code == 422


async def test_the_list_never_shows_another_users_applications(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, _ = await signed_in(db_client, db_session)
    other_headers, other_id = await signed_in(db_client, db_session, "other@example.com")
    await track(db_client, other_headers, await new_job(db_session, other_id))

    mine = (await db_client.get(APPLICATIONS, headers=headers)).json()

    assert mine["items"] == [] and mine["total"] == 0
    assert sum(mine["counts"].values()) == 0


# --- the reminder to follow up --------------------------------------------------------------------


@pytest.fixture
def on_new_years_day(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(application_service, "_today", lambda: date(2027, 1, 1))


@pytest.mark.usefixtures("on_new_years_day")
async def test_applying_sets_a_reminder_a_week_later_and_any_other_move_removes_it(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, user_id = await signed_in(db_client, db_session)
    created = await track(db_client, headers, await new_job(db_session, user_id))
    url = f"{APPLICATIONS}/{created['id']}"
    assert created["follow_up_on"] is None

    applied = (await db_client.patch(url, headers=headers, json={"status": "applied"})).json()
    assert applied["follow_up_on"] == "2027-01-08"

    for status in ("replied", "interview", "offer", "rejected", "shortlisted"):
        await db_client.patch(url, headers=headers, json={"status": "applied"})
        moved = (await db_client.patch(url, headers=headers, json={"status": status})).json()
        assert moved["follow_up_on"] is None, status


@pytest.mark.usefixtures("on_new_years_day")
async def test_a_job_tracked_as_applied_starts_with_a_reminder(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, user_id = await signed_in(db_client, db_session)

    created = await track(db_client, headers, await new_job(db_session, user_id), status="applied")

    assert created["follow_up_on"] == "2027-01-08"


@pytest.mark.usefixtures("on_new_years_day")
async def test_the_users_own_date_wins_and_stays_until_the_next_move(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, user_id = await signed_in(db_client, db_session)
    created = await track(db_client, headers, await new_job(db_session, user_id))
    url = f"{APPLICATIONS}/{created['id']}"

    async def change(**body: Any) -> Any:
        response = await db_client.patch(url, headers=headers, json=body)
        assert response.status_code == 200, response.text
        return response.json()["follow_up_on"]

    assert await change(status="interview", follow_up_on="2027-01-20") == "2027-01-20"
    assert await change(notes="They call next week") == "2027-01-20"
    assert await change(status="interview") == "2027-01-20"  # not a move
    assert await change(follow_up_on=None) is None
    assert await change(status="applied", follow_up_on=None) is None
    history = (await db_client.get(url, headers=headers)).json()["events"]
    assert len(history) == 3  # a new date is not a move


@pytest.mark.usefixtures("on_new_years_day")
async def test_due_by_lists_only_what_is_due_and_the_longest_waiting_first(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, user_id = await signed_in(db_client, db_session)
    for day in ("2027-01-08", "2027-01-05", "2027-01-09", None):
        created = await track(db_client, headers, await new_job(db_session, user_id))
        url = f"{APPLICATIONS}/{created['id']}"
        body = {"status": "interview", "follow_up_on": day}
        await db_client.patch(url, headers=headers, json=body)
    other_headers, other_id = await signed_in(db_client, db_session, "other@example.com")
    await track(db_client, other_headers, await new_job(db_session, other_id), status="applied")

    async def due(query: str) -> Any:
        return (await db_client.get(f"{APPLICATIONS}?{query}", headers=headers)).json()

    listed = await due("due_by=2027-01-08")
    assert [item["follow_up_on"] for item in listed["items"]] == ["2027-01-05", "2027-01-08"]
    assert listed["total"] == 2
    assert listed["counts"]["interview"] == 4  # the counts ignore the filter
    assert (await due("due_by=2027-01-04"))["total"] == 0
    assert (await due("due_by=2027-01-08&status=applied"))["total"] == 0


# --- one application ----------------------------------------------------------------------------


async def test_a_move_and_new_notes_show_up_in_the_detail_and_the_history(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, user_id = await signed_in(db_client, db_session)
    created = await track(db_client, headers, await new_job(db_session, user_id))
    url = f"{APPLICATIONS}/{created['id']}"

    patched = await db_client.patch(
        url, headers=headers, json={"status": "applied", "notes": "Sent on Monday"}
    )
    fetched = (await db_client.get(url, headers=headers)).json()

    assert patched.status_code == 200
    assert patched.json() == fetched
    assert (fetched["status"], fetched["notes"], fetched["has_notes"]) == (
        "applied",
        "Sent on Monday",
        True,
    )
    assert [(e["from_status"], e["to_status"]) for e in fetched["events"]] == [
        (None, "shortlisted"),
        ("shortlisted", "applied"),
    ]


async def test_notes_and_draft_are_cleared_with_null_and_kept_when_not_sent(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, user_id = await signed_in(db_client, db_session)
    created = await track(db_client, headers, await new_job(db_session, user_id))
    url = f"{APPLICATIONS}/{created['id']}"
    await db_client.patch(url, headers=headers, json={"notes": "n", "email_draft": "d"})

    kept = (await db_client.patch(url, headers=headers, json={"status": "replied"})).json()
    cleared = (await db_client.patch(url, headers=headers, json={"email_draft": None})).json()

    assert (kept["notes"], kept["email_draft"]) == ("n", "d")
    assert (cleared["notes"], cleared["email_draft"]) == ("n", None)


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"status": None},
        {"status": "new"},
        {"notes": "x" * (MAX_NOTES_CHARS + 1)},
        {"email_draft": "x" * (MAX_DRAFT_CHARS + 1)},
        {"sent_at": "2026-01-01"},
        {"follow_up_on": "next week"},
        {"status": "applied", "follow_up_on": "2026-02-30"},
    ],
)
async def test_a_bad_update_is_a_422_and_changes_nothing(
    db_client: AsyncClient, db_session: AsyncSession, body: dict[str, Any]
) -> None:
    headers, user_id = await signed_in(db_client, db_session)
    created = await track(db_client, headers, await new_job(db_session, user_id))
    url = f"{APPLICATIONS}/{created['id']}"

    response = await db_client.patch(url, headers=headers, json=body)

    assert response.status_code == 422
    assert (await db_client.get(url, headers=headers)).json() == created


async def test_another_users_application_is_a_404_for_every_verb(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    owner_headers, owner_id = await signed_in(db_client, db_session)
    headers, _ = await signed_in(db_client, db_session, "other@example.com")
    created = await track(db_client, owner_headers, await new_job(db_session, owner_id))
    url = f"{APPLICATIONS}/{created['id']}"
    missing = f"{APPLICATIONS}/{uuid.uuid4()}"

    for target in (url, missing):
        answers = [
            await db_client.get(target, headers=headers),
            await db_client.patch(target, headers=headers, json={"notes": "mine now"}),
            await db_client.delete(target, headers=headers),
        ]
        assert [a.status_code for a in answers] == [404, 404, 404]
        assert {a.text for a in answers} == {answers[0].text}  # all the same answer

    assert (await db_client.get(url, headers=owner_headers)).json() == created


async def test_deleting_an_application_stops_tracking_and_frees_the_job(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, user_id = await signed_in(db_client, db_session)
    job_id = await new_job(db_session, user_id)
    created = await track(db_client, headers, job_id)
    url = f"{APPLICATIONS}/{created['id']}"

    deleted = await db_client.delete(url, headers=headers)

    assert deleted.status_code == 204 and deleted.content == b""
    assert (await db_client.get(url, headers=headers)).status_code == 404
    again = await track(db_client, headers, job_id)  # the job is tracked from scratch
    assert [e["to_status"] for e in again["events"]] == ["shortlisted"]


# --- what the responses may contain -------------------------------------------------------------


def test_the_response_models_list_every_field() -> None:
    assert set(MatchJobOut.model_fields) == {
        "id",
        "source_id",
        "title",
        "company",
        "stack",
        "seniority",
        "remote_policy",
        "salary_min",
        "salary_max",
        "salary_currency",
        "salary_period",
        "posted_at",
        "apply_email",
        "apply_url",
        "post_url",
    }  # the job as a card shows it: no post text
    assert set(ApplicationOut.model_fields) == {
        "id",
        "status",
        "job",
        "snapshot",
        "score",
        "has_notes",
        "has_draft",
        "follow_up_on",
        "created_at",
        "updated_at",
    }
    assert set(ApplicationDetailOut.model_fields) == set(ApplicationOut.model_fields) | {
        "notes",
        "email_draft",
        "events",
    }
    assert set(ApplicationSnapshotOut.model_fields) == {
        "title",
        "company",
        "apply_url",
        "apply_email",
        "source_name",
        "post_url",
    }
    assert set(ApplicationEventOut.model_fields) == {"from_status", "to_status", "created_at"}
    assert set(ApplicationPage.model_fields) == {"items", "total", "limit", "offset", "counts"}
    assert set(StatusCountsOut.model_fields) == {
        "shortlisted",
        "applied",
        "replied",
        "interview",
        "offer",
        "rejected",
    }


async def test_the_post_text_is_never_returned(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, user_id = await signed_in(db_client, db_session)
    created = await track(db_client, headers, await new_job(db_session, user_id))

    listed = await db_client.get(APPLICATIONS, headers=headers)

    assert "raw_text" not in created["job"]
    assert POST[:30] not in listed.text and POST[:30] not in str(created)


async def test_the_notes_and_the_draft_never_reach_a_list_a_log_or_an_error(
    db_client: AsyncClient, db_session: AsyncSession, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    headers, user_id = await signed_in(db_client, db_session)
    created = await track(db_client, headers, await new_job(db_session, user_id))
    url = f"{APPLICATIONS}/{created['id']}"
    await db_client.patch(url, headers=headers, json={"notes": CANARY, "email_draft": CANARY})

    listed = await db_client.get(APPLICATIONS, headers=headers)
    too_long = await db_client.patch(url, headers=headers, json={"notes": CANARY * MAX_NOTES_CHARS})
    detail = await db_client.get(url, headers=headers)

    assert detail.json()["notes"] == CANARY  # the owner's detail does return the text
    assert CANARY not in listed.text  # a card carries only has_notes / has_draft
    assert too_long.status_code == 422 and CANARY not in too_long.text
    assert CANARY not in caplog.text


# --- after the post is deleted ------------------------------------------------------------------


async def delete_feeds(
    client: AsyncClient, session: AsyncSession, headers: dict[str, str], user_id: uuid.UUID
) -> None:
    for source_id in await session.scalars(select(Source.id).where(Source.user_id == user_id)):
        response = await client.delete(f"/api/v1/sources/{source_id}", headers=headers)
        assert response.status_code == 204


async def test_a_new_card_already_carries_the_copy_of_its_job(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, user_id = await signed_in(db_client, db_session)

    created = await track(db_client, headers, await new_job(db_session, user_id))

    assert created["job"]["title"] == created["snapshot"]["title"] is not None
    assert created["snapshot"]["source_name"]


async def test_deleting_the_feed_leaves_the_card_with_the_copy_and_no_job(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, user_id = await signed_in(db_client, db_session)
    created = await track(db_client, headers, await new_job(db_session, user_id))
    url = f"{APPLICATIONS}/{created['id']}"
    await db_client.patch(url, headers=headers, json={"notes": "my note"})

    await delete_feeds(db_client, db_session, headers, user_id)

    listed = (await db_client.get(APPLICATIONS, headers=headers)).json()
    [card] = listed["items"]
    assert (card["job"], card["score"]) == (None, None)
    assert card["snapshot"] == created["snapshot"]
    assert card["has_notes"] is True
    assert listed["total"] == 1 and listed["counts"]["shortlisted"] == 1
    detail = (await db_client.get(url, headers=headers)).json()
    assert detail["notes"] == "my note" and len(detail["events"]) == 1


async def test_an_application_without_a_post_can_still_be_changed_and_deleted(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, user_id = await signed_in(db_client, db_session)
    created = await track(db_client, headers, await new_job(db_session, user_id))
    url = f"{APPLICATIONS}/{created['id']}"
    await delete_feeds(db_client, db_session, headers, user_id)
    other_headers, _ = await signed_in(db_client, db_session, "other@example.com")
    assert (await db_client.get(url, headers=other_headers)).status_code == 404

    moved = await db_client.patch(url, headers=headers, json={"status": "applied"})

    assert moved.status_code == 200
    assert moved.json()["status"] == "applied" and moved.json()["job"] is None
    assert moved.json()["snapshot"] == created["snapshot"]  # nothing left to refresh it from
    assert (await db_client.delete(url, headers=headers)).status_code == 204
