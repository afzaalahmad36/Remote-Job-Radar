"""Lists of matches and jobs say which jobs the user already tracks (ids and a status only)."""

from typing import Any

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.job import JobRead
from tests.integration.test_applications_api import APPLICATIONS, track
from tests.integration.test_matches_api import scored_user

CANARY = "CANARY-TRACKED-NOTES"


async def by_job(client: AsyncClient, url: str, headers: dict[str, str]) -> dict[str, Any]:
    items = (await client.get(url, headers=headers)).json()["items"]
    return {item["job"]["id"] if "job" in item else item["id"]: item for item in items}


async def test_a_tracked_match_carries_its_application_and_the_others_are_null(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, _, (near, far) = await scored_user(db_client, db_session)
    created = await track(db_client, headers, near, status="applied")

    items = await by_job(db_client, "/api/v1/matches?include_filtered=true", headers)

    assert items[str(near)]["application_id"] == created["id"]
    assert items[str(near)]["application_status"] == "applied"
    assert items[str(far)]["application_id"] is None
    assert items[str(far)]["application_status"] is None


async def test_the_state_follows_a_move_and_a_delete(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, _, (near, _far) = await scored_user(db_client, db_session)
    created = await track(db_client, headers, near)
    url = f"{APPLICATIONS}/{created['id']}"

    await db_client.patch(url, headers=headers, json={"status": "interview"})
    moved = await by_job(db_client, "/api/v1/matches?include_filtered=true", headers)
    await db_client.delete(url, headers=headers)
    deleted = await by_job(db_client, "/api/v1/matches?include_filtered=true", headers)

    assert moved[str(near)]["application_status"] == "interview"
    assert deleted[str(near)]["application_id"] is None


async def test_a_tracked_job_in_the_jobs_list_carries_its_application(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, _, (near, far) = await scored_user(db_client, db_session)
    created = await track(db_client, headers, far)

    items = await by_job(db_client, "/api/v1/jobs", headers)

    assert items[str(far)]["application_id"] == created["id"]
    assert items[str(far)]["application_status"] == "shortlisted"
    assert items[str(near)]["application_id"] is None


async def test_the_notes_and_the_draft_never_reach_the_lists(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, _, (near, _far) = await scored_user(db_client, db_session)
    created = await track(db_client, headers, near)
    await db_client.patch(
        f"{APPLICATIONS}/{created['id']}",
        headers=headers,
        json={"notes": CANARY, "email_draft": CANARY},
    )

    matches = await db_client.get("/api/v1/matches?include_filtered=true", headers=headers)
    jobs = await db_client.get("/api/v1/jobs", headers=headers)

    assert CANARY not in matches.text
    assert CANARY not in jobs.text


async def test_another_users_tracking_is_never_shown(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    owner_headers, _, (near, _far) = await scored_user(db_client, db_session, "owner@example.com")
    other_headers, _, _ = await scored_user(db_client, db_session, "other@example.com")
    await track(db_client, owner_headers, near)

    other = await by_job(db_client, "/api/v1/matches?include_filtered=true", other_headers)

    assert all(item["application_id"] is None for item in other.values())
    assert str(near) not in other


def test_the_jobs_response_lists_exactly_these_fields() -> None:
    assert set(JobRead.model_fields) == {
        "id", "source_id", "external_id", "raw_text", "posted_at", "extraction_status",
        "created_at", "title", "company", "stack", "seniority", "salary_min", "salary_max",
        "salary_currency", "remote_policy", "apply_email", "apply_url", "application_id",
        "application_status", "post_url",
    }  # fmt: skip
