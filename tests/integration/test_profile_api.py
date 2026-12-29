"""The user's details for job forms. Every person here is invented."""

import json
import logging

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ApplicationProfile, User
from app.schemas.profile import ProfileRead, ProfileWrite
from tests.auth_helpers import auth_headers

PROFILE = "/api/v1/profile"
FULL = {
    "full_name": "Alex Example",
    "email": "alex@example.com",
    "phone": "+44 20 7946 0000",
    "location": "Leeds, UK",
    "linkedin_url": "https://linkedin.com/in/alex-example",
    "github_url": "https://github.com/alex-example",
    "portfolio_url": "https://alex.example.com/work?tab=1",
    "introduction": "I build web apps.\n\nMostly with Python.",
    "notice_period": "One month",
    "salary_expectation": "USD 90,000 per year",
    "work_permit": "Citizen",
    "projects": [
        {
            "name": "Radar",
            "description": "Finds jobs and scores them.",
            "skills": ["Python", "PostgreSQL"],
            "url": "https://radar.example.com",
        },
        {"name": "Shop", "description": "A web shop.", "skills": [], "url": None},
    ],
}
EMPTY: dict[str, object] = {**dict.fromkeys(FULL), "projects": []}
PROJECT = {"name": "Radar", "description": "Finds jobs."}
CANARY = "PROFILE-CANARY-58"


async def count_rows(session: AsyncSession) -> int:
    return await session.scalar(select(func.count()).select_from(ApplicationProfile)) or 0


async def test_every_endpoint_needs_a_login(db_client: AsyncClient) -> None:
    assert (await db_client.get(PROFILE)).status_code == 401
    assert (await db_client.put(PROFILE, json={})).status_code == 401
    assert (await db_client.delete(PROFILE)).status_code == 401


async def test_before_the_first_save_everything_is_empty_and_no_row_is_created(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    ann = await auth_headers(db_client, "ann@example.com")

    response = await db_client.get(PROFILE, headers=ann)

    assert response.status_code == 200
    assert response.json() == {**EMPTY, "updated_at": None}
    assert await count_rows(db_session) == 0


async def test_the_details_come_back_exactly_as_written(db_client: AsyncClient) -> None:
    """Not masked, unlike a CV: a masked phone number could not be pasted into a form."""
    ann = await auth_headers(db_client, "ann@example.com")

    saved = await db_client.put(PROFILE, json=FULL, headers=ann)

    assert saved.status_code == 200
    body = saved.json()
    assert {key: body[key] for key in FULL} == FULL
    assert body["updated_at"]
    assert (await db_client.get(PROFILE, headers=ann)).json() == body


async def test_saving_again_replaces_everything_and_keeps_one_row(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    ann = await auth_headers(db_client, "ann@example.com")
    await db_client.put(PROFILE, json=FULL, headers=ann)

    changed = {"phone": "555 0100", "projects": []}
    body = (await db_client.put(PROFILE, json=changed, headers=ann)).json()

    assert {key: body[key] for key in FULL} == {**EMPTY, "phone": "555 0100"}
    assert await count_rows(db_session) == 1


async def test_projects_a_save_does_not_mention_stay_and_an_empty_list_deletes_them(
    db_client: AsyncClient,
) -> None:
    """So a client that does not know the field cannot delete them by saving a phone number."""
    ann = await auth_headers(db_client, "ann@example.com")
    await db_client.put(PROFILE, json=FULL, headers=ann)

    body = (await db_client.put(PROFILE, json={"phone": "555 0100"}, headers=ann)).json()
    assert body["projects"] == FULL["projects"]
    assert body["full_name"] is None

    await db_client.put(PROFILE, json={"projects": []}, headers=ann)
    assert (await db_client.get(PROFILE, headers=ann)).json()["projects"] == []


async def test_a_project_is_tidied_and_its_skills_get_the_dictionary_spelling(
    db_client: AsyncClient,
) -> None:
    ann = await auth_headers(db_client, "ann@example.com")
    sent = {
        "name": "  Radar\n",
        "description": "Finds\r\n\r\njobs.\x00 ",
        "skills": ["postgres", " ", "PostgreSQL", "Own  Tool"],
        "url": "radar.example.com",
    }

    response = await db_client.put(PROFILE, json={"projects": [sent]}, headers=ann)

    assert response.status_code == 200, response.text
    assert response.json()["projects"] == [
        {
            "name": "Radar",
            "description": "Finds jobs.",
            "skills": ["PostgreSQL", "Own Tool"],
            "url": "https://radar.example.com",
        }
    ]


async def test_the_largest_allowed_projects_are_accepted(db_client: AsyncClient) -> None:
    ann = await auth_headers(db_client, "ann@example.com")
    largest = {
        "name": "n" * 100,
        "description": "d" * 300,
        "skills": [f"{n:02}" + "s" * 48 for n in range(20)],
    }

    response = await db_client.put(PROFILE, json={"projects": [largest] * 10}, headers=ann)

    assert response.status_code == 200, response.text
    assert len(response.json()["projects"]) == 10


async def test_deleting_removes_the_row_and_may_be_repeated(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    ann = await auth_headers(db_client, "ann@example.com")
    await db_client.put(PROFILE, json=FULL, headers=ann)

    first = await db_client.delete(PROFILE, headers=ann)
    assert (first.status_code, first.content) == (204, b"")
    assert await count_rows(db_session) == 0
    assert (await db_client.delete(PROFILE, headers=ann)).status_code == 204
    assert (await db_client.get(PROFILE, headers=ann)).json()["full_name"] is None


async def test_a_user_only_ever_reaches_their_own_details(db_client: AsyncClient) -> None:
    ann = await auth_headers(db_client, "ann@example.com")
    bob = await auth_headers(db_client, "bob@example.com")
    await db_client.put(PROFILE, json=FULL, headers=ann)

    assert (await db_client.get(PROFILE, headers=bob)).json()["full_name"] is None
    await db_client.put(PROFILE, json={"full_name": "Bob Example"}, headers=bob)
    await db_client.delete(PROFILE, headers=bob)

    assert (await db_client.get(PROFILE, headers=ann)).json()["full_name"] == "Alex Example"


@pytest.mark.parametrize(
    ("field", "sent", "stored"),
    [
        ("full_name", "  Alex \t Example\n", "Alex Example"),
        ("full_name", "Al\x00ex\x07", "Alex"),  # Postgres would refuse the NUL
        ("full_name", "José 王", "José 王"),
        ("full_name", " \n ", None),
        ("email", " alex+jobs@example.com ", "alex+jobs@example.com"),
        ("introduction", "One\r\n\r\nTwo\x00 ", "One\n\nTwo"),
        ("introduction", "  ", None),
        ("linkedin_url", "linkedin.com/in/alex", "https://linkedin.com/in/alex"),
        ("portfolio_url", "http://example.com:8080/a", "http://example.com:8080/a"),
        ("github_url", "", None),
        ("notice_period", "x" * 200, "x" * 200),
    ],
)
async def test_values_are_tidied(
    db_client: AsyncClient, field: str, sent: str, stored: str | None
) -> None:
    ann = await auth_headers(db_client, "ann@example.com")

    response = await db_client.put(PROFILE, json={field: sent}, headers=ann)

    assert response.status_code == 200, response.text
    assert response.json()[field] == stored


@pytest.mark.parametrize(
    "body",
    [
        {"full_name": CANARY + "x" * 200},
        {"phone": CANARY + "5" * 50},
        {"introduction": CANARY + "x" * 2_000},
        {"email": CANARY},
        {"email": f"{CANARY}@"},
        {"email": f"a@example.com, {CANARY}@example.com"},
        {"linkedin_url": f"javascript:alert('{CANARY}')"},
        {"linkedin_url": f"ftp://example.com/{CANARY}"},
        {"github_url": f"https://bank.example@{CANARY}.example/"},
        {"github_url": f"https://example.com/{CANARY} b"},
        {"portfolio_url": CANARY},  # no dot: not an address
        {"portfolio_url": f"https://[{CANARY}/"},
        {"portfolio_url": "example.com/" + CANARY + "x" * 500},
        {"full_name": [CANARY]},
        {"password": CANARY},  # not a field
        {"projects": None},
        {"projects": CANARY},
        {"projects": [PROJECT] * 11},
        {"projects": [{"name": CANARY}]},  # no description
        {"projects": [{**PROJECT, "name": " \n "}]},
        {"projects": [{**PROJECT, "name": CANARY + "x" * 100}]},
        {"projects": [{**PROJECT, "description": CANARY + "x" * 300}]},
        {"projects": [{**PROJECT, "skills": [CANARY + "x" * 50]}]},
        {"projects": [{**PROJECT, "skills": [f"{CANARY}-{n}" for n in range(21)]}]},
        {"projects": [{**PROJECT, "url": f"javascript:{CANARY}"}]},
        {"projects": [{**PROJECT, "secret": CANARY}]},
    ],
)
async def test_a_refused_value_is_a_422_that_does_not_repeat_it(
    db_client: AsyncClient, db_session: AsyncSession, body: dict[str, object]
) -> None:
    ann = await auth_headers(db_client, "ann@example.com")

    response = await db_client.put(PROFILE, json=body, headers=ann)

    assert response.status_code == 422, response.text
    assert CANARY.lower() not in response.text.lower()
    assert await count_rows(db_session) == 0


async def test_the_details_never_reach_a_log_line(
    db_client: AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    ann = await auth_headers(db_client, "ann@example.com")

    with caplog.at_level(logging.DEBUG):
        project = {"name": CANARY, "description": CANARY, "skills": [CANARY]}
        body = {"full_name": CANARY, "introduction": CANARY, "projects": [project]}
        assert (await db_client.put(PROFILE, json=body, headers=ann)).status_code == 200
        assert CANARY in (await db_client.get(PROFILE, headers=ann)).text
        await db_client.put(PROFILE, json={"email": CANARY}, headers=ann)
        await db_client.delete(PROFILE, headers=ann)

    assert CANARY not in caplog.text
    assert CANARY not in json.dumps([str(vars(record)) for record in caplog.records])


async def test_the_database_allows_one_profile_per_user_and_limits_the_introduction(
    db_client: AsyncClient, db_session: AsyncSession
) -> None:
    await auth_headers(db_client, "ann@example.com")
    ann = await db_session.scalar(select(User.id).where(User.email == "ann@example.com"))
    insert = text(
        "INSERT INTO application_profiles (id, user_id, introduction) "
        "VALUES (gen_random_uuid(), :user, repeat('x', :size))"
    )

    with pytest.raises(IntegrityError, match="introduction_size"):
        async with db_session.begin_nested():
            await db_session.execute(insert, {"user": ann, "size": 2_001})
    await db_session.execute(insert, {"user": ann, "size": 2_000})
    with pytest.raises(IntegrityError, match="uq_application_profiles_user_id"):
        async with db_session.begin_nested():
            await db_session.execute(insert, {"user": ann, "size": 1})


@pytest.mark.parametrize("projects", ["{}", "null", '"x"', str([1] * 11)])
async def test_the_database_holds_only_a_list_of_at_most_10_projects(
    db_client: AsyncClient, db_session: AsyncSession, projects: str
) -> None:
    await auth_headers(db_client, "ann@example.com")
    insert = text(
        "INSERT INTO application_profiles (id, user_id, projects) "
        "SELECT gen_random_uuid(), id, CAST(:projects AS jsonb) FROM users"
    )

    with pytest.raises(IntegrityError, match="projects_size"):
        async with db_session.begin_nested():
            await db_session.execute(insert, {"projects": projects})


def test_the_request_and_the_response_list_exactly_these_fields() -> None:
    assert set(ProfileWrite.model_fields) == set(FULL)
    assert set(ProfileRead.model_fields) == {*FULL, "updated_at"}
