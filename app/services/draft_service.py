"""An application email drafted from a template. Nothing is stored and nothing is sent.

It reads the job's public fields and the CV's skill names (the list, never the CV text) and hands
them to the pure template in `app/drafts/`. The user's notes are not read. The user copies the
draft into the application's `email_draft` themselves (a PATCH) after editing it.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.drafts.email import DraftFacts, EmailDraft, render_email, shared_skills
from app.models import Application, Cv, Job


async def draft_email(
    session: AsyncSession, user_id: uuid.UUID, application_id: uuid.UUID
) -> EmailDraft:
    """The draft for one of the user's applications, or NotFoundError.

    Someone else's application is the same error as a missing one. A user with no CV gets a draft
    without the skills sentence, and so does an application whose post was deleted: its copy of
    the job holds no stack.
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
        return render_email(DraftFacts(copy_title, copy_company, (), copy_email))
    # Only the skills column is selected: the CV's text is never loaded here.
    cv_skills = await session.scalar(select(Cv.skills).where(Cv.user_id == user_id))
    return render_email(DraftFacts(title, company, shared_skills(stack, cv_skills or []), email))
