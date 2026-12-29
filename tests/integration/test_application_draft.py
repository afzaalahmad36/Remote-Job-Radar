"""POST /applications/{id}/draft: a template email from the job and the CV's skill names."""

import logging
import uuid
from typing import Any

from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Application
from tests.integration.test_applications_api import (
    APPLICATIONS,
    POST,
    delete_feeds,
    signed_in,
    track,
)
from tests.integration.test_match_service import add_cv, add_job

CV_CANARY = "CANARY-CV-TEXT-4471"
NOTES_CANARY = "CANARY-NOTES-4471"
PROFILE = "/api/v1/profile"
DETAILS = {
    "full_name": "Alex Example",
    "github_url": "https://github.com/alex-example",
    "projects": [
        {"name": "Shop", "description": "A web shop.", "skills": ["React"]},
        {
            "name": "Radar",
            "description": "Finds jobs.",
            "skills": ["python"],
            "url": "https://radar.example.com",
        },
    ],
}


async def tracked_job(
    client: AsyncClient,
    session: AsyncSession,
    headers: dict[str, str],
    user_id: uuid.UUID,
    *,
    stack: list[str],
    **fields: Any,
) -> str:
    job = await add_job(session, user_id, body=POST, stack=stack)
    for name, value in fields.items():  # add_job fixes the title, so set the rest afterwards
        setattr(job, name, value)
    await session.flush()
    return str((await track(client, headers, job.id))["id"])


async def test_the_draft_names_the_job_and_the_skills_both_sides_have(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, user_id = await signed_in(db_client, db_session)
    await add_cv(db_session, user_id, skills=["python", "Docker"])
    application_id = await tracked_job(
        db_client,
        db_session,
        headers,
        user_id,
        stack=["Python", "Go", "Docker"],
        title="Backend Engineer",
        company="Acme Corp",
        apply_email="jobs@acme.example",
    )

    response = await db_client.post(f"{APPLICATIONS}/{application_id}/draft", headers=headers)

    assert response.status_code == 200
    draft = response.json()
    assert set(draft) == {"subject", "body", "mailto"}
    assert draft["subject"] == "Application: Backend Engineer"
    assert "Backend Engineer position at Acme Corp" in draft["body"]
    assert "My CV lists Python and Docker," in draft["body"]
    assert "Go" not in draft["body"].replace("Good", "")  # the CV does not name Go
    assert draft["mailto"].startswith("mailto:jobs@acme.example?subject=")


async def test_without_a_cv_the_draft_has_no_skills_sentence(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, user_id = await signed_in(db_client, db_session)
    application_id = await tracked_job(db_client, db_session, headers, user_id, stack=["Python"])

    response = await db_client.post(f"{APPLICATIONS}/{application_id}/draft", headers=headers)

    assert response.status_code == 200
    assert "My CV lists" not in response.json()["body"]


async def test_a_post_with_no_apply_email_has_no_mailto(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, user_id = await signed_in(db_client, db_session)
    application_id = await tracked_job(db_client, db_session, headers, user_id, stack=[])

    draft = (await db_client.post(f"{APPLICATIONS}/{application_id}/draft", headers=headers)).json()

    assert draft["mailto"] is None
    assert draft["body"]


async def test_a_draft_stores_nothing(db_client: AsyncClient, db_session: AsyncSession) -> None:
    headers, user_id = await signed_in(db_client, db_session)
    application_id = await tracked_job(db_client, db_session, headers, user_id, stack=["Python"])

    await db_client.post(f"{APPLICATIONS}/{application_id}/draft", headers=headers)

    stored = await db_session.scalar(select(Application.email_draft))
    assert stored is None
    assert await db_session.scalar(select(func.count()).select_from(Application)) == 1


async def test_another_users_application_is_a_404(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    owner_headers, owner_id = await signed_in(db_client, db_session, "owner@example.com")
    application_id = await tracked_job(db_client, db_session, owner_headers, owner_id, stack=[])
    other_headers, _ = await signed_in(db_client, db_session, "other@example.com")

    other = await db_client.post(f"{APPLICATIONS}/{application_id}/draft", headers=other_headers)
    missing = await db_client.post(f"{APPLICATIONS}/{uuid.uuid4()}/draft", headers=other_headers)

    assert other.status_code == 404
    assert other.json() == missing.json()


async def test_the_draft_needs_a_login(db_client: AsyncClient) -> None:
    response = await db_client.post(f"{APPLICATIONS}/{uuid.uuid4()}/draft")

    assert response.status_code == 401


async def test_the_cv_text_and_the_notes_never_reach_the_draft_or_the_logs(
    db_client: AsyncClient, db_session: AsyncSession, caplog: Any
) -> None:
    headers, user_id = await signed_in(db_client, db_session)
    await add_cv(db_session, user_id, skills=["Python"], body=f"Python developer. {CV_CANARY}")
    application_id = await tracked_job(db_client, db_session, headers, user_id, stack=["Python"])
    await db_client.patch(
        f"{APPLICATIONS}/{application_id}", headers=headers, json={"notes": NOTES_CANARY}
    )

    with caplog.at_level(logging.DEBUG):
        response = await db_client.post(f"{APPLICATIONS}/{application_id}/draft", headers=headers)

    assert response.status_code == 200
    for canary in (CV_CANARY, NOTES_CANARY):
        assert canary not in response.text
        assert canary not in caplog.text


async def test_the_draft_still_works_from_the_copy_after_the_post_is_deleted(
    db_client: AsyncClient, db_session: AsyncSession, caplog: Any
) -> None:
    headers, user_id = await signed_in(db_client, db_session)
    await add_cv(db_session, user_id, skills=["Python"], body=f"Python developer. {CV_CANARY}")
    application_id = await tracked_job(
        db_client,
        db_session,
        headers,
        user_id,
        stack=["Python"],
        title="Backend Engineer",
        company="Acme Corp",
        apply_email="jobs@acme.example",
    )
    url = f"{APPLICATIONS}/{application_id}"
    await db_client.patch(url, headers=headers, json={"notes": NOTES_CANARY})
    await delete_feeds(db_client, db_session, headers, user_id)

    with caplog.at_level(logging.DEBUG):
        response = await db_client.post(f"{url}/draft", headers=headers)

    assert response.status_code == 200
    draft = response.json()
    assert "Backend Engineer position at Acme Corp" in draft["body"]
    assert "My CV lists" not in draft["body"]  # the copy holds no stack
    assert draft["mailto"].startswith("mailto:jobs@acme.example?subject=")
    copy = (
        await db_session.execute(
            select(
                Application.job_title,
                Application.job_company,
                Application.job_apply_url,
                Application.job_apply_email,
                Application.job_source_name,
            )
        )
    ).one()
    for canary in (CV_CANARY, NOTES_CANARY):
        assert canary not in response.text
        assert canary not in caplog.text
        assert canary not in repr(tuple(copy))


async def test_the_draft_is_signed_and_names_the_project_that_suits_the_job(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, user_id = await signed_in(db_client, db_session)
    application_id = await tracked_job(db_client, db_session, headers, user_id, stack=["Python"])
    assert (await db_client.put(PROFILE, headers=headers, json=DETAILS)).status_code == 200

    draft = (await db_client.post(f"{APPLICATIONS}/{application_id}/draft", headers=headers)).json()

    assert (
        "A project I have worked on:\n- Radar: Finds jobs.\n  https://radar.example.com\n\n"
        in draft["body"]
    )
    assert "Shop" not in draft["body"]
    assert draft["body"].endswith("Best regards,\nAlex Example\nhttps://github.com/alex-example")


async def test_after_the_post_is_deleted_the_draft_names_the_first_project(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    headers, user_id = await signed_in(db_client, db_session)
    application_id = await tracked_job(db_client, db_session, headers, user_id, stack=["Python"])
    await db_client.put(PROFILE, headers=headers, json=DETAILS)
    await delete_feeds(db_client, db_session, headers, user_id)

    draft = (await db_client.post(f"{APPLICATIONS}/{application_id}/draft", headers=headers)).json()

    assert "- Shop: A web shop." in draft["body"]
    assert "Radar" not in draft["body"]
    assert "Alex Example" in draft["body"]


async def test_a_draft_never_uses_another_users_details(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    other, _ = await signed_in(db_client, db_session, "other@example.com")
    await db_client.put(PROFILE, headers=other, json=DETAILS)
    headers, user_id = await signed_in(db_client, db_session, "owner@example.com")
    application_id = await tracked_job(db_client, db_session, headers, user_id, stack=["Python"])

    draft = (await db_client.post(f"{APPLICATIONS}/{application_id}/draft", headers=headers)).json()

    assert draft["body"].endswith("Best regards,\n[Your name]")
    assert "Radar" not in draft["body"]


async def test_the_other_saved_details_never_reach_the_draft_and_none_reach_the_logs(
    db_client: AsyncClient, db_session: AsyncSession, caplog: Any
) -> None:
    headers, user_id = await signed_in(db_client, db_session)
    application_id = await tracked_job(db_client, db_session, headers, user_id, stack=["Python"])
    private = {
        "phone": "PRIVATE-1",
        "email": "private-2@example.com",
        "location": "PRIVATE-3",
        "introduction": "PRIVATE-4",
        "notice_period": "PRIVATE-5",
        "salary_expectation": "PRIVATE-6",
        "work_permit": "PRIVATE-7",
    }
    saved = await db_client.put(PROFILE, headers=headers, json={**DETAILS, **private})
    assert saved.status_code == 200

    with caplog.at_level(logging.DEBUG):
        response = await db_client.post(f"{APPLICATIONS}/{application_id}/draft", headers=headers)

    assert "Radar" in response.text
    for value in private.values():
        assert value not in response.text
        assert value not in caplog.text
    for shown in ("Alex Example", "alex-example", "Finds jobs"):
        assert shown not in caplog.text
