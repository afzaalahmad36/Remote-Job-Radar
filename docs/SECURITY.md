# Security

## Reporting a problem

Please do **not** open a public issue for a security problem. Use GitHub's private reporting: the
**Security** tab of the repository, then **Report a vulnerability** (the owner has to switch this on,
see "Settings to turn on"). Say what you found, how to reproduce it, and what it lets someone do.
This is a portfolio project that is not deployed: only the `main` branch is looked after.

## What checks the dependencies

| What | When | Fails when |
|---|---|---|
| `pip-audit` on the locked runtime Python packages (`.github/workflows/security.yml`) | a pull request that changes `uv.lock`, `pyproject.toml` or this workflow, and every Monday | any known vulnerability, or a package it could not check |
| `npm audit --audit-level=high` on the web app's lockfile | the same | a high or critical advisory, runtime or development |
| Dependabot (`.github/dependabot.yml`) | every Monday | never fails: it opens pull requests |
| Every GitHub Action is pinned to a full commit, not a tag | always | a test fails on an unpinned one |

Dependabot groups minor and patch updates, so a week is about one pull request per ecosystem. It
does **not** touch the Node image (it must equal `frontend/.nvmrc`) or the Python image's version
(it must equal `.python-version`): those are moved by hand, together with the file they must match.

The audit is **not a required check**: a workflow skipped by its `paths` filter never reports, and a
required check that never reports blocks the merge. Read its result on the pull request and in the
weekly run.

Not covered yet: the container images' operating-system packages and the source code itself (image
scanning and CodeQL are planned, see the roadmap), and anything a scanner cannot know: a flaw in
our own code, or a vulnerability nobody has published.

## A failed audit

1. **Read what it says.** It names the package, the installed version and the version that fixes it.
2. **Fix it, the default.** Python: `uv lock --upgrade-package NAME`, then run the tests. npm:
   `npm audit fix` in `frontend/`, or an `overrides` entry in `package.json` when the fix is a
   transitive package that its parent has not updated yet. Look at what changed in the lockfile
   diff: only the named packages should move.
3. **A weekly run failed and no pull request is open?** That is a new advisory for a package we
   already lock. Do step 2 in a pull request of its own.
4. **No fixed version exists yet?** Decide whether the vulnerable code can be reached here. If it
   cannot, accept the advisory for now: one line in `.github/audit-ignore.txt`,
   `ADVISORY-ID | why it does not apply here | review by YYYY-MM-DD`. A line without a real reason
   or with a date that has passed **fails the audit**, so an accepted advisory is looked at again.
   Remove the line as soon as a fix exists. npm has no such list: if no fix exists, move or replace
   the dependency, or accept the red run and say so in the pull request.

## Settings to turn on

These are repository settings, not files, so no pull request can set them. In **Settings**:

- **Code security**: Dependabot alerts, Dependabot security updates, Private vulnerability
  reporting, and Secret scanning with Push protection (free for a public repository).
- **Branches**: protect `main`: require a pull request and the `CI` checks (`quality`,
  `docker-build`, `web`, `web-e2e`) to pass. Do **not** add `Security audits`.
- **Actions**: under General, set workflow permissions to read-only (the workflows say so
  themselves, this makes it the default for any new one).
