"""An application email drafted from a template. Nothing is stored and nothing is sent.

It reads the job's public fields, the CV's skill names (the list, never the CV text) and, from the
details for job forms, the name, the links and the projects (never the phone, the address or the
rest), and hands them to the pure template in `app/drafts/`. The user's notes are not read. The
user copies the draft into the application's `email_draft` themselves (a PATCH) after editing it.
"""

import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.drafts.email import (
    DraftFacts,
    DraftProject,
    EmailDraft,
    Sender,
    matching_projects,
    render_email,
    shared_skills,
)
from app.models import Application, ApplicationProfile, Cv, Job


async def draft_email(
    session: AsyncSession, user_id: uuid.UUID, application_id: uuid.UUID
) -> EmailDraft:
    """The draft for one of the user's applications, or NotFoundError.

    Someone else's application is the same error as a missing one. A user with no CV gets a draft
    without the skills sentence, and so does an application whose post was deleted: its copy of
    the job holds no stack (the draft then names the user's first project).
    """
    found = (
        await session.execute(
            select(
                Application.job_title,
                Application.job_company,
                Application.job_apply_email,
                Job.id,
                Job.title,
                Job.company,
                Job.stack,
                Job.apply_email,
            )
            .outerjoin(Job, Job.id == Application.job_id)
            .where(Application.id == application_id, Application.user_id == user_id)
        )
    ).first()
    if found is None:
        raise NotFoundError("Application not found")
    copy_title, copy_company, copy_email, job_id, title, company, stack, email = found
    if job_id is None:
        sender = await _sender(session, user_id, ())
        return render_email(DraftFacts(copy_title, copy_company, (), copy_email, sender))
    # Only the skills column is selected: the CV's text is never loaded here.
    cv_skills = await session.scalar(select(Cv.skills).where(Cv.user_id == user_id))
    shared = shared_skills(stack, cv_skills or [])
    sender = await _sender(session, user_id, stack)
    return render_email(DraftFacts(title, company, shared, email, sender))


async def _sender(session: AsyncSession, user_id: uuid.UUID, stack: Sequence[str]) -> Sender:
    """The saved name, links and the projects that suit the job. Only these columns are selected."""
    saved = (
        await session.execute(
            select(
                ApplicationProfile.full_name,
                ApplicationProfile.linkedin_url,
                ApplicationProfile.github_url,
                ApplicationProfile.portfolio_url,
                ApplicationProfile.projects,
            ).where(ApplicationProfile.user_id == user_id)
        )
    ).first()
    if saved is None:
        return Sender()
    name, linkedin, github, portfolio, stored = saved
    projects = [DraftProject(p["name"], p["description"], p["skills"], p["url"]) for p in stored]
    links = [link for link in (linkedin, github, portfolio) if link]
    return Sender(name, links, matching_projects(stack, projects))
