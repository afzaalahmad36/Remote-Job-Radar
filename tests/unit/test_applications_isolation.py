"""The application path holds the user's notes and drafts: it must not reach a model, the network
or the logs."""

import ast
from pathlib import Path

import pytest

from tests.unit.test_cv_privacy import forbidden_imports as forbidden_imports_directly
from tests.unit.test_embedding_isolation import forbidden_imports

APP = Path(__file__).resolve().parent.parent.parent / "app"

ROUTER = APP / "routers" / "applications.py"
APPLICATION_PATH = [
    APP / "models" / "application.py",
    APP / "schemas" / "application.py",
    APP / "services" / "application_service.py",
    APP / "services" / "application_snapshot.py",
    APP / "services" / "draft_service.py",
    APP / "drafts" / "email.py",
]


@pytest.mark.parametrize("path", APPLICATION_PATH, ids=lambda p: str(p.relative_to(APP)))
def test_the_application_path_reaches_no_llm_and_no_http_client_even_indirectly(
    path: Path,
) -> None:
    assert forbidden_imports(APP, path) == []


def test_the_router_imports_no_llm_or_network_module_directly() -> None:
    # A router imports api_deps, which legitimately reaches the task queue and the URL checks, so
    # only its own imports are checked (as for the CV and preferences routers).
    assert forbidden_imports_directly(APP, ROUTER, follow=False) == []


@pytest.mark.parametrize("path", [*APPLICATION_PATH, ROUTER], ids=lambda p: str(p.relative_to(APP)))
def test_the_application_path_imports_no_celery_task(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imported = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    imported |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}

    assert not {name for name in imported if name.startswith(("app.tasks", "app.cv"))}


@pytest.mark.parametrize("path", [*APPLICATION_PATH, ROUTER], ids=lambda p: str(p.relative_to(APP)))
def test_the_application_path_never_logs_or_prints(path: Path) -> None:
    """The simplest way to keep the notes out of the logs is not to log anything here."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    called = {
        n.func.id
        for n in ast.walk(tree)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
    }

    assert "logging" not in imported
    assert "print" not in called


def _attributes(path: Path) -> set[tuple[str, str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {
        (node.value.id, node.attr)
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
    }


@pytest.mark.parametrize(
    "path", [APP / "services" / "draft_service.py", APP / "drafts" / "email.py"], ids=str
)
def test_the_draft_never_reads_the_cv_text_or_the_users_notes(path: Path) -> None:
    attributes = _attributes(path)

    assert ("Cv", "text") not in attributes
    assert ("Application", "notes") not in attributes
    assert ("Application", "email_draft") not in attributes


def test_a_draft_reads_only_the_name_the_links_and_the_projects_from_the_saved_details() -> None:
    """Not the phone, the email address, the salary expectation or anything added later."""
    source = (APP / "services" / "draft_service.py").read_text(encoding="utf-8")
    used = {
        attribute
        for name, attribute in _attributes(APP / "services" / "draft_service.py")
        if name == "ApplicationProfile"
    }

    assert used == {
        "user_id",
        "full_name",
        "linkedin_url",
        "github_url",
        "portfolio_url",
        "projects",
    }
    # Never the whole row, nor the service that returns it.
    assert "select(ApplicationProfile)" not in source
    assert "profile_service" not in source
