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
    without the skills sentence.
    """
    job = (
        await session.execute(
            select(Job.title, Job.company, Job.stack, Job.apply_email)
            .join(Application, Application.job_id == Job.id)
            .where(Application.id == application_id, Application.user_id == user_id)
        )
    ).first()
    if job is None:
        raise NotFoundError("Application not found")
    # Only the skills column is selected: the CV's text is never loaded here.
    cv_skills = await session.scalar(select(Cv.skills).where(Cv.user_id == user_id))
    return render_email(
        DraftFacts(
            job_title=job.title,
            company=job.company,
            shared_skills=shared_skills(job.stack, cv_skills or []),
            apply_email=job.apply_email,
        )
    )
