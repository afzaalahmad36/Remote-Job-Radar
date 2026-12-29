"""The application email as a plain template: no model, no network, no database.

It is a function from a few facts to text, so the same facts always give the same draft and a test
can check every sentence. A sentence that needs a fact we do not have is left out (never invented,
never a bracket to fill), except the sign-off: when the user saved no name it ends with the
placeholder `[Your name]`, which they replace when they edit the draft.

The facts are the job's public fields, the skills the CV and the job both name, and the name,
links and projects the user saved, whose words are quoted as they are. The CV's text is never an
input here.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from urllib.parse import quote

from app.extraction.stack import canonical_name

SIGN_OFF_NAME = "[Your name]"
MAX_SHARED_SKILLS = 8  # a draft that lists 20 skills reads like a keyword dump
MAX_PROJECTS_IN_DRAFT = 2
_MAX_FIELD_CHARS = 200  # a title or company longer than this is a parsing accident


@dataclass(frozen=True)
class DraftProject:
    """One project as the user saved it (already tidied and size-limited by its schema)."""

    name: str
    description: str
    skills: Sequence[str]
    url: str | None


@dataclass(frozen=True)
class Sender:
    """What the user saved about themselves for a draft; nothing saved gives the placeholder."""

    name: str | None = None
    links: Sequence[str] = ()
    projects: Sequence[DraftProject] = ()  # only the ones to mention, see `matching_projects`


@dataclass(frozen=True)
class DraftFacts:
    """Everything the template may use. Any text field may be missing."""

    job_title: str | None
    company: str | None
    shared_skills: Sequence[str]
    apply_email: str | None
    sender: Sender = field(default_factory=Sender)


@dataclass(frozen=True)
class EmailDraft:
    subject: str
    body: str
    mailto: str | None  # a link that opens the user's mail program; None without an apply email


def shared_skills(job_stack: Iterable[str], cv_skills: Iterable[str]) -> list[str]:
    """The job's stack entries that the CV also names, in the job's order, at most 8.

    Both sides are compared through the technology dictionary (so "Postgres" and "PostgreSQL" are
    one thing); a name the dictionary does not know is compared as lower-case text. The job's
    spelling (the dictionary's, when it has one) is the one shown.
    """
    have = {_key(name) for name in cv_skills}
    found: list[str] = []
    seen: set[str] = set()
    for name in job_stack:
        key = _key(name)
        if key in have and key not in seen:
            seen.add(key)
            found.append(canonical_name(name) or name)
    return found[:MAX_SHARED_SKILLS]


def matching_projects(
    job_stack: Iterable[str], projects: Sequence[DraftProject]
) -> list[DraftProject]:
    """The projects worth naming for this job: at most 2, most skills in common first.

    Equal counts keep the user's own order. When the job names no skills there is nothing to
    compare, so it is the user's first project; when it names some and no project shares any, none.
    """
    wanted = {_key(name) for name in job_stack}
    if not wanted:
        return list(projects[:1])
    counted = [(len(wanted & {_key(s) for s in project.skills}), project) for project in projects]
    # `sorted` is stable: projects with the same count stay in the order the user gave them.
    ranked = sorted(counted, key=lambda pair: pair[0], reverse=True)
    return [project for count, project in ranked if count > 0][:MAX_PROJECTS_IN_DRAFT]


def render_email(facts: DraftFacts) -> EmailDraft:
    """Build the subject, the body and the `mailto:` link from the facts."""
    title = _clean(facts.job_title)
    company = _clean(facts.company)
    subject = f"Application: {title}" if title else "Job application"
    names = [name for name in map(_clean, facts.shared_skills) if name]
    body = _body(title, company, names, facts.sender)
    return EmailDraft(subject=subject, body=body, mailto=_mailto(facts.apply_email, subject, body))


def _body(title: str | None, company: str | None, names: list[str], sender: Sender) -> str:
    role = f"the {title} position" if title else "the position you advertised"
    place = f" at {company}" if company else ""
    paragraphs = [
        f"Hello {company} team," if company else "Hello,",
        f"I would like to apply for {role}{place}.",
    ]
    if names:
        verb = "appears" if len(names) == 1 else "appear"
        paragraphs.append(f"My CV lists {_join(names)}, which also {verb} in your post.")
    if sender.projects:
        paragraphs.append(_projects(sender.projects))
    paragraphs += [
        "My CV is attached. I would be glad to talk about the role.",
        "Thank you for your time.",
        "\n".join(["Best regards,", _clean(sender.name) or SIGN_OFF_NAME, *sender.links]),
    ]
    return "\n\n".join(paragraphs)


def _projects(projects: Sequence[DraftProject]) -> str:
    """A short list in the user's words. The heading claims nothing about the job."""
    lines = ["A project I have worked on:" if len(projects) == 1 else "Projects I have worked on:"]
    for project in projects:
        lines.append(f"- {project.name}: {project.description}")
        if project.url:
            lines.append(f"  {project.url}")
    return "\n".join(lines)


def _mailto(address: str | None, subject: str, body: str) -> str | None:
    if not address or not address.strip():
        return None
    # Everything is percent-encoded, so a newline or "&" in a field can never add a header.
    to = quote(address.strip(), safe="@+.-_")
    text = quote(body.replace("\n", "\r\n"), safe="")
    return f"mailto:{to}?subject={quote(subject, safe='')}&body={text}"


def _join(names: list[str]) -> str:
    if len(names) == 1:
        return names[0]
    return f"{', '.join(names[:-1])} and {names[-1]}"


def _clean(value: str | None) -> str | None:
    """One line, trimmed and capped; blank becomes None (a post can hold odd whitespace)."""
    if value is None:
        return None
    text = " ".join(value.split())[:_MAX_FIELD_CHARS].strip()
    return text or None


def _key(name: str) -> str:
    return canonical_name(name) or " ".join(name.casefold().split())
