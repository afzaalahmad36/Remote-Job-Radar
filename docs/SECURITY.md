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
| Trivy on the two images we build (`.github/workflows/image-scan.yml`) | a pull request that changes a Dockerfile, a lockfile or the ignore file, pushes to `main`, and every Monday | a **fixable CRITICAL** vulnerability, or any HIGH or CRITICAL secret in the image layers |
| The same scan's report | pushes to `main` and every Monday | never fails: every HIGH and CRITICAL vulnerability, unfixed ones too, goes to the Security tab |
| CodeQL on our Python and TypeScript (`.github/workflows/codeql.yml`) | pull requests to `main`, pushes to `main`, every Monday | never fails: alerts go to the Security tab |
| Dependabot (`.github/dependabot.yml`) | every Monday | never fails: it opens pull requests |
| Every GitHub Action is pinned to a full commit, not a tag | always | a test fails on an unpinned one |

Dependabot groups minor and patch updates, so a week is about one pull request per ecosystem. It
does **not** touch the Node image (it must equal `frontend/.nvmrc`) or the Python image's version
(it must equal `.python-version`): those are moved by hand, together with the file they must match.

The audit and the image scan are **not required checks**: a workflow skipped by its `paths` filter
never reports, and a required check that never reports blocks the merge. Read their results on the
pull request and in the weekly run. CodeQL runs on every pull request to `main` but is not required
either, until its first alerts have been looked at.

**Why the image check ignores unfixed findings.** The Debian base images carry dozens of HIGH
findings that have no fix yet (47 in the backend image when this was set up); nothing we do can
clear them, so a check on them would be red for good and teach everyone to ignore it. They are in
the weekly report instead. The checks stop what *can* be fixed: a CRITICAL with a fix, and secrets.

**The images are updated at build time.** Both Dockerfiles run `apt-get upgrade` in the final stage,
because the Node image is pinned to an exact version (it must equal `frontend/.nvmrc`) and so its
Debian packages would otherwise stay as old as that release. The price: the operating-system layer
is not the same bytes on every build. The web image also has no npm, npx, corepack or yarn: nothing
runs them, and the packages bundled inside npm were 33 of the findings (one critical).

Not covered: the third-party images the production stack pulls (`pgvector`, `redis`, `caddy`), the
base images' own pinning by digest (roadmap), and anything a scanner cannot know: a flaw in our own
code that CodeQL does not recognise, or a vulnerability nobody has published.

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

## A failed image scan

1. **Read which check failed.** The log names the package, the installed version and the fixed one.
2. **A fixable CRITICAL vulnerability.** If it is an operating-system package, rebuilding the image
   normally fixes it (the Dockerfile upgrades the packages). Re-run the workflow; if it is still
   there, the fix has not reached Debian's repositories yet. If it is a Python or npm package, bump
   it as in "A failed audit". If it is in the base image itself and cannot be updated, accept it
   (step 4) until it can.
3. **A secret in an image.** Treat the secret as **leaked**: replace it where it is used, then find
   how it got into the image (a `COPY` of too much, a missing line in `.dockerignore`) and fix that.
   Do not accept a secret finding.
4. **Accepting a finding.** Only when the vulnerable code cannot be reached here and no fix exists:
   an entry in `.trivyignore.yaml` with `id`, `statement` (why it does not apply) and `expired_at`.
   After that date Trivy stops honouring the entry and the check fails again, which is the point.
   A test refuses an entry without a reason or a date.
5. **The weekly report** is in **Security, Code scanning**, under the categories `trivy-api` and
   `trivy-web`. It lists what the checks do not stop: read it now and then, and fix what has become
   fixable.

## Settings to turn on

These are repository settings, not files, so no pull request can set them. In **Settings**:

- **Code security**: Dependabot alerts, Dependabot security updates, Private vulnerability
  reporting, and Secret scanning with Push protection (free for a public repository).
- **Code scanning**: it must be **enabled** for the scan results to show in the Security tab, but
  leave its **"default setup" off**: `codeql.yml` is the setup, and the two conflict.
- **Branches**: protect `main`: require a pull request and the `CI` checks (`quality`,
  `docker-build`, `web`, `web-e2e`) to pass. Do **not** add `Security audits`, `Image scan` or
  `CodeQL` (see above).
- **Actions**: under General, set workflow permissions to read-only (the workflows say so
  themselves, this makes it the default for any new one).
