"""The email template: each sentence is decided by a fact; a missing fact drops its sentence."""

from urllib.parse import parse_qs, unquote, urlsplit

from app.drafts.email import (
    MAX_SHARED_SKILLS,
    DraftFacts,
    DraftProject,
    Sender,
    matching_projects,
    render_email,
    shared_skills,
)


def facts(**changes: object) -> DraftFacts:
    base: dict[str, object] = {
        "job_title": "Senior Backend Engineer",
        "company": "Acme Corp",
        "shared_skills": ["Python", "PostgreSQL"],
        "apply_email": "jobs@acme.example",
    }
    return DraftFacts(**{**base, **changes})  # type: ignore[arg-type]


def test_a_full_draft_has_every_sentence() -> None:
    draft = render_email(facts())

    assert draft.subject == "Application: Senior Backend Engineer"
    assert draft.body == (
        "Hello Acme Corp team,\n\n"
        "I would like to apply for the Senior Backend Engineer position at Acme Corp.\n\n"
        "My CV lists Python and PostgreSQL, which also appear in your post.\n\n"
        "My CV is attached. I would be glad to talk about the role.\n\n"
        "Thank you for your time.\n\n"
        "Best regards,\n[Your name]"
    )


def test_the_same_facts_give_the_same_draft() -> None:
    assert render_email(facts()) == render_email(facts())


def test_no_shared_skills_leaves_the_skills_sentence_out() -> None:
    body = render_email(facts(shared_skills=[])).body

    assert "My CV lists" not in body
    assert "[" not in body.replace("[Your name]", "")


def test_no_company_leaves_the_company_out() -> None:
    body = render_email(facts(company=None)).body

    assert body.startswith("Hello,\n\n")
    assert " at " not in body.split("\n\n")[1]


def test_no_title_still_gives_a_usable_draft() -> None:
    draft = render_email(facts(job_title=None))

    assert draft.subject == "Job application"
    assert "the position you advertised" in draft.body


def test_blank_fields_count_as_missing() -> None:
    draft = render_email(facts(job_title="   ", company="\n", shared_skills=[" "]))

    assert draft.subject == "Job application"
    assert draft.body.startswith("Hello,")
    assert "My CV lists" not in draft.body


def test_three_skills_are_listed_with_commas_and_and() -> None:
    body = render_email(facts(shared_skills=["Python", "Go", "SQL"])).body

    assert "My CV lists Python, Go and SQL," in body


def test_one_skill_is_named_alone() -> None:
    body = render_email(facts(shared_skills=["Python"])).body

    assert "My CV lists Python, which also appears in your post." in body


def test_without_a_saved_name_the_sign_off_is_the_placeholder() -> None:
    for sender in (Sender(), Sender(name="  ")):
        assert render_email(facts(sender=sender)).body.endswith("Best regards,\n[Your name]")


def test_the_sign_off_has_the_saved_name_and_links() -> None:
    links = ["https://github.com/alex-example", "https://alex.example.com"]
    body = render_email(facts(sender=Sender("Alex Example", links))).body

    assert body.endswith(
        "Best regards,\nAlex Example\nhttps://github.com/alex-example\nhttps://alex.example.com"
    )
    assert "[" not in body


def test_saved_links_without_a_name_keep_the_placeholder() -> None:
    body = render_email(facts(sender=Sender(links=["https://alex.example.com"]))).body

    assert body.endswith("Best regards,\n[Your name]\nhttps://alex.example.com")


def project(name: str, *skills: str, url: str | None = None) -> DraftProject:
    return DraftProject(name, f"{name} does things.", skills, url)


def test_projects_are_quoted_in_the_users_words_before_the_cv_sentence() -> None:
    projects = [project("Radar", url="https://radar.example.com"), project("Shop")]
    paragraphs = render_email(facts(sender=Sender(projects=projects))).body.split("\n\n")

    assert paragraphs[3] == (
        "Projects I have worked on:\n"
        "- Radar: Radar does things.\n"
        "  https://radar.example.com\n"
        "- Shop: Shop does things."
    )
    assert paragraphs[4].startswith("My CV is attached.")


def test_one_project_has_a_singular_heading() -> None:
    body = render_email(facts(sender=Sender(projects=[project("Radar")]))).body

    assert "A project I have worked on:\n- Radar: Radar does things.\n\n" in body


def test_the_projects_with_most_skills_in_common_come_first_and_at_most_two() -> None:
    one, two, three = (
        project("One", "Python"),
        project("Two", "python", "postgres"),
        project("Three", "Docker"),
    )

    assert matching_projects(["Python", "PostgreSQL", "Docker"], [one, two, three]) == [two, one]


def test_projects_that_share_as_many_skills_keep_the_users_order() -> None:
    projects = [project("B", "Python"), project("A", "Python")]

    assert matching_projects(["Python"], projects) == projects


def test_a_job_that_names_no_skills_gets_the_first_project() -> None:
    projects = [project("First"), project("Second", "Python")]

    assert matching_projects([], projects) == projects[:1]
    assert matching_projects([], []) == []


def test_no_project_is_named_when_none_shares_a_skill_with_the_job() -> None:
    assert matching_projects(["Go"], [project("One", "Python"), project("Two")]) == []


def test_whitespace_and_newlines_in_a_post_title_are_collapsed() -> None:
    draft = render_email(facts(job_title="Backend\r\nEngineer\t (m/f/d)"))

    assert draft.subject == "Application: Backend Engineer (m/f/d)"
    assert "\r" not in draft.subject and "\n" not in draft.subject


def test_a_very_long_title_is_cut() -> None:
    assert len(render_email(facts(job_title="x" * 5000)).subject) < 300


def test_mailto_carries_the_address_the_subject_and_the_body() -> None:
    draft = render_email(facts())
    assert draft.mailto is not None
    parts = urlsplit(draft.mailto)
    query = parse_qs(parts.query, keep_blank_values=True)

    assert parts.scheme == "mailto"
    assert unquote(parts.path) == "jobs@acme.example"
    assert query["subject"] == [draft.subject]
    assert query["body"] == [draft.body.replace("\n", "\r\n")]


def test_mailto_cannot_be_used_to_add_headers() -> None:
    draft = render_email(facts(job_title="Dev&bcc=evil@x.example", apply_email="a@b.example"))
    assert draft.mailto is not None

    query = parse_qs(urlsplit(draft.mailto).query)

    assert set(query) == {"subject", "body"}
    assert "&bcc=" not in draft.mailto


def test_no_apply_email_means_no_mailto_but_the_text_is_still_there() -> None:
    for missing in (None, "", "  "):
        draft = render_email(facts(apply_email=missing))
        assert draft.mailto is None
        assert draft.body


def test_shared_skills_follow_the_jobs_order_and_the_dictionary_spelling() -> None:
    result = shared_skills(["Docker", "postgres", "Python"], ["python", "PostgreSQL"])

    assert result == ["PostgreSQL", "Python"]


def test_shared_skills_compare_unknown_names_as_folded_text() -> None:
    assert shared_skills(["Some  Tool"], ["some tool"]) == ["Some  Tool"]


def test_shared_skills_have_no_duplicates_and_a_cap() -> None:
    many = [f"Tool{n}" for n in range(30)]

    assert shared_skills(["Python", "python"], ["Python"]) == ["Python"]
    assert len(shared_skills(many, many)) == MAX_SHARED_SKILLS


def test_nothing_in_common_gives_an_empty_list() -> None:
    assert shared_skills(["Go"], ["Python"]) == []
    assert shared_skills([], ["Python"]) == []
