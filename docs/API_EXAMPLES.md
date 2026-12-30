# Profile API examples: CV, skills and preferences

All paths are under `/api/v1` and need a login (`401` without one). The examples use `curl`,
assume the API runs on `http://localhost:8000` and use `jq` only to pick the token out of the
reply. Use an **invented** CV (see `tests/fixtures/cv/`), never a real one, in screenshots and docs.

```bash
BASE=http://localhost:8000/api/v1

# Register once, then log in. The access token goes in the Authorization header.
curl -s -X POST "$BASE/auth/register" -H 'Content-Type: application/json' \
  -d '{"email": "alex@example.com", "password": "correct-horse-battery"}'
TOKEN=$(curl -s -X POST "$BASE/auth/login" -H 'Content-Type: application/json' \
  -d '{"email": "alex@example.com", "password": "correct-horse-battery"}' | jq -r .access_token)
```

## Upload a CV: `PUT /cv`

**The request body is the file itself, not a multipart form.** There is no `-F` and no field
name: send the bytes with `--data-binary` and say what they are in `Content-Type`
(`application/pdf`, `text/plain` or `application/octet-stream`). The content decides the format
(`%PDF-` at the start is a PDF, anything else must be UTF-8 text), so a wrong header or file name
changes nothing.

```bash
# A PDF
curl -s -X PUT "$BASE/cv" \
  -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/pdf' \
  --data-binary @alex_example.pdf

# Plain text
curl -s -X PUT "$BASE/cv" \
  -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: text/plain' \
  --data-binary @tests/fixtures/cv/alex_example.txt
```

Use `--data-binary`, not `-d`: `-d` strips line breaks, which would flatten the CV. Uploading
again replaces the CV (one per user). The reply holds the stored text, with emails, phone numbers
and links masked, so you can check exactly what the system keeps. The file itself is never stored.

| Status | Code | Meaning |
|---|---|---|
| 200 | | stored (the reply is the `CvRead` document) |
| 413 | `cv_too_large` | more than 2 MB |
| 415 | `cv_unsupported_type` | not a PDF or UTF-8 text |
| 422 | `cv_unreadable` | damaged, password protected, no text (a scanned PDF), too many pages (10), too long (30,000 characters) |
| 429 | `rate_limited` | more than 5 uploads per minute |
| 503 | `cv_busy` | all PDF readers are in use; try again shortly |

```bash
curl -s "$BASE/cv" -H "Authorization: Bearer $TOKEN"                   # read it back
curl -s -X DELETE "$BASE/cv" -H "Authorization: Bearer $TOKEN" -i      # 204: delete it for good
```

## Skills: `GET` / `PUT /cv/skills`

When a CV is uploaded its skills are read from the text with the same technology dictionary the
job rules use (so a CV skill and a job's stack entry are spelled the same). Reading returns the
list, whether you edited it, and two **suggestions**, each with the kind of match that produced
it. Suggestions are only shown to you: nothing scores or filters with them.

```bash
curl -s "$BASE/cv/skills" -H "Authorization: Bearer $TOKEN"
# {"skills": ["Python", "FastAPI", ...], "edited": false,
#  "suggestions": {"years_of_experience": {"value": 6, "match": "years phrase"},
#                  "seniority": {"value": "senior", "match": "title keyword in the current role"}},
#  "updated_at": "..."}

# Replace the whole list. Names the dictionary knows are spelled its way ("postgres" is stored
# as "PostgreSQL"); any other name is kept as you typed it. Duplicates are dropped.
curl -s -X PUT "$BASE/cv/skills" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"skills": ["Python", "postgres", "Team leadership"]}'
```

> **A new upload discards your edited skills.** Uploading a CV again (`PUT /cv`) reads the skills
> from the new text and sets `edited` back to `false`: the edit was for the old document.
>
> **A CV stored before this feature has an empty skills list** (`"skills": []`) until you save a
> list with `PUT /cv/skills` or upload the CV again.

At most 100 skills of 50 characters each.

How skills are found: the same technology dictionary the job rules use. Words that are too
ambiguous to count in a sentence ("Go", "R", "C", "Swift", "Rust", "Ruby", ...) count only inside a
skills-style list: a line under a heading such as `Skills`, `Technologies`, `Tech stack` or
`Languages`, or a comma/slash separated line that names at least two other known technologies,
and only as a whole list item. `Skills: Python, Go, SQL` gives all three; "Go-To-Market" and "go to
production" give nothing. Anything the finder misses, add with `PUT /cv/skills`.

## Preferences: `GET` / `PUT /preferences`

Nothing is saved until you save it. Reading before the first save returns empty preferences
(`updated_at` is `null`) and creates no row. `PUT` **replaces** everything: a field you leave out
is cleared. An empty list means "no preference".

```bash
curl -s -X PUT "$BASE/preferences" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{
        "seniority_levels": ["senior", "lead"],
        "remote_policies": ["remote"],
        "min_salary": 90000,
        "salary_currency": "USD",
        "salary_period": "year",
        "notes": "No fintech, please."
      }'
curl -s "$BASE/preferences" -H "Authorization: Bearer $TOKEN"
```

## Details for job forms: `GET` / `PUT` / `DELETE /profile`

What application forms keep asking for, kept so you can copy it. The app never fills in or sends a
form. Every field is optional; `PUT` **replaces** everything, so a field you leave out is cleared.
The one exception is `projects`: leave it out and the saved ones stay, send `[]` to delete them.
The values are stored **as written** (not masked like a CV), are never logged, scored or sent to a
model, and are deleted with the account. An email draft uses the name, the three links and the
projects, and nothing else from here. Do not put passwords or ID numbers here.

```bash
curl -s -X PUT "$BASE/profile" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{
        "full_name": "Alex Example",
        "email": "alex@example.com",
        "phone": "+44 20 7946 0000",
        "location": "Leeds, UK",
        "linkedin_url": "linkedin.com/in/alex-example",
        "github_url": "https://github.com/alex-example",
        "portfolio_url": "https://alex.example.com",
        "introduction": "I build web apps, mostly with Python.",
        "notice_period": "One month",
        "salary_expectation": "USD 90,000 per year",
        "work_permit": "Citizen",
        "projects": [
          {
            "name": "Job Radar",
            "description": "Collects job posts and scores them against a CV.",
            "skills": ["Python", "FastAPI", "PostgreSQL"],
            "url": "https://github.com/alex-example/job-radar"
          }
        ]
      }'
curl -s "$BASE/profile" -H "Authorization: Bearer $TOKEN"
curl -s -X DELETE "$BASE/profile" -H "Authorization: Bearer $TOKEN"   # 204, also when empty
```

A link without `https://` gets it. The introduction holds 2,000 characters, a link 500, the phone 50
and every other line 200. At most 10 projects, each with a name (100), a description of one or two
sentences (300), up to 20 skills and an optional link.

Levels: `intern junior mid senior lead principal`. Policies: `remote hybrid onsite`. Periods:
`year month week day hour`. A minimum salary needs an amount, a 3-letter currency and a period
together (`422` otherwise). The notes are personal data: emails, phone numbers and links in them
are masked like in a CV, and they are never logged or sent to a model.

## Limits: what one user may own and how fast one may write

| Limit | Default (setting) | When it is reached |
|---|---|---|
| sources | 20 (`MAX_SOURCES_PER_USER`) | `POST /sources`: `409 quota_exceeded` |
| tracked jobs | 1,000 (`MAX_APPLICATIONS_PER_USER`) | `POST /applications`: `409 quota_exceeded` |
| stored posts | 5,000 (`MAX_JOBS_PER_USER`) | new posts are not stored; the source's `last_error` says so |
| writes | 60 a minute (`WRITE_RATE_LIMIT_*`) | `429 rate_limited` with `Retry-After` |

```json
{"detail": "You have reached the limit of 20 sources. Delete one to add another.",
 "code": "quota_exceeded", "quota": "sources", "limit": 20}
```

`quota` is `sources` or `applications`, so a client can say which. Deleting one makes room (a
paused source still counts). Nothing is ever deleted to make room, and lowering a limit leaves
what a user already has. The write limit covers sources, applications, preferences and skills,
in one bucket per user; reading is never limited, and syncs, extraction retries, re-scores and CV
uploads have buckets of their own. The post limit counts all of a user's sources together and
can be passed by at most what one feed brings, when two of them are fetched at the same moment.

## Your account: change the password, delete the account

```bash
# Change the password. Every session ends (this one too): sign in again afterwards.
curl -s -X POST "$BASE/users/me/password" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"current_password": "correct-horse-battery", "new_password": "a-brand-new-passphrase"}'
# 204 No Content

# Delete the account and everything it owns. Needs the password; there is no undo.
curl -s -X DELETE "$BASE/users/me" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"password": "a-brand-new-passphrase"}'
# 204 No Content
```

A wrong password is `403 wrong_password`, **not** a 401 (a client that treats 401 as "the session is
over" would sign you out for a typo). Wrong passwords count against the same limit as failed
sign-ins (`429 rate_limited` once it is used up, even for the right password). A new password equal
to the current one is `422 password_unchanged`; the rules for a new password are the same as at
sign-up (8 to 128 characters). Deleting removes the sources and their jobs, the CV, preferences,
matches and applications at once. Encrypted backups made earlier still hold the account until they
expire (`BACKUP_KEEP_DAYS`, 7 by default).

## Applications: track the jobs you apply for

A job nobody has acted on is "new" (it has no application). Tracking one creates an application
with a status, notes, an email draft and a history. **The app never sends anything**: you apply
by hand and move the card. Statuses: `shortlisted applied replied interview offer rejected`; any
status may move to any other, and every move is recorded.

```bash
JOB=<a job id from GET /jobs>

# Start tracking (the status is "shortlisted" unless you pass one, e.g. {"status": "applied"}).
curl -s -X POST "$BASE/applications"   -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json'   -d "{\"job_id\": \"$JOB\"}"
# 409 {"code": "already_tracked", "application_id": "..."} if you track it already;
# 404 for a job that is not yours (the same as one that does not exist).

APP_ID=<the id in the reply>

# Your board: most recently changed first. `counts` has all six statuses whatever the filter;
# a card says only whether notes and a draft exist (has_notes, has_draft), never their text.
curl -s "$BASE/applications?status=applied&limit=20" -H "Authorization: Bearer $TOKEN"

# Move it and write a note. Only the fields you send change; null (or blank) clears notes/draft.
curl -s -X PATCH "$BASE/applications/$APP_ID"   -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json'   -d '{"status": "applied", "notes": "Sent my CV on Monday"}'

# The reminder: a move to "applied" sets `follow_up_on` to a week from now, any other move removes
# it. Send your own date (or null for none), alone or together with a status.
curl -s -X PATCH "$BASE/applications/$APP_ID" -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"follow_up_on": "2027-01-15"}'
# What is due by a day (pass your own today), the longest waiting first.
curl -s "$BASE/applications?due_by=2027-01-15" -H "Authorization: Bearer $TOKEN"

# A template email for the job (no model; nothing is stored or sent). `mailto` is a link that
# opens your mail program, or null when the post gives no apply email. Edit the text, then save
# what you keep with PATCH {"email_draft": "..."}.
curl -s -X POST "$BASE/applications/$APP_ID/draft" -H "Authorization: Bearer $TOKEN"
# {"subject": "Application: Backend Engineer", "body": "Hello Acme team, ...", "mailto": "mailto:..."}

# The detail has the notes, the draft and the history (oldest event first).
curl -s "$BASE/applications/$APP_ID" -H "Authorization: Bearer $TOKEN"

# Stop tracking (204): its notes, draft and history are deleted, the job stays.
curl -s -X DELETE "$BASE/applications/$APP_ID" -H "Authorization: Bearer $TOKEN"
```

The draft names the role and company, lists the skills your CV and the job both name (only the
skill list is read, never the CV text), quotes up to 2 of your saved projects and ends with your
saved name and links (`[Your name]` when no name is saved). The projects are the ones that share
most skills with the job; when the post names no skills it is your first project, and when none
shares a skill the draft names none. A sentence whose fact is missing is left out.

Notes are at most 5,000 characters and a draft at most 10,000 (`422` beyond). Both are personal
data: never logged and never sent to a model.

Deleting a source deletes its jobs but **keeps the applications** that track them. Their `job`
becomes `null` (and `score` with it), and `snapshot` still holds the title, company, apply link,
apply email, feed name and `post_url` (the link to the original post); a draft is written from that copy, without the skills sentence. Adding
the same feed again does not re-link them: tracking one of its new jobs makes a second card.

## Walkthrough on Windows (PowerShell + `curl.exe`)

The same flow from the start, for **Windows PowerShell 5.1** or PowerShell 7, using only the
invented persona Alex (`tests/fixtures/cv/alex_example.txt`) and the invented demo posts. Type
`curl.exe`, not `curl`: in Windows PowerShell 5.1 `curl` is an alias of `Invoke-WebRequest`, which
takes different options.

**Before you start**, publish the database port, start the stack and seed the demo account, all as
described under "Run it" in the [README](../README.md#run-it). In short, from the repository root,
with the override file in place:

```powershell
docker compose up --build -d --wait
$env:DATABASE_URL = "postgresql+asyncpg://postgres:postgres@127.0.0.1:5434/jobradar"
uv run python -m scripts.seed_demo          # prints the demo login ONCE: copy the password
```

The seed script stores about 20 invented posts, runs the extraction rules on them and tracks
seven of them (invented notes), so the board and `GET /applications` have something to show. It does
not embed or score: that is the background stack's job (step 4 below shows how to wait for it).
`--demo-password` gives a fixed, public password instead; use it only on a throwaway local
database.

### 1. Register and log in

JSON bodies go through a file, because quotes inside a PowerShell string are easy to get wrong.
`[System.IO.File]::WriteAllText` writes UTF-8 **without** a byte-order mark; in Windows PowerShell
5.1, `Set-Content -Encoding utf8` adds one and the API would reject the body.

```powershell
$base = "http://localhost:8000/api/v1"
$tmp  = Join-Path $env:TEMP "jobradar-body.json"

# Optional: your own new account (it has no jobs until it has a source).
[System.IO.File]::WriteAllText($tmp, '{"email": "alex.demo@example.com", "password": "correct-horse-battery"}')
curl.exe -s -X POST "$base/auth/register" -H "Content-Type: application/json" -d "@$tmp"

# The seeded demo account: use the password the seed script printed.
$password = "PASTE-THE-PRINTED-PASSWORD"
[System.IO.File]::WriteAllText($tmp, (@{ email = "demo@example.com"; password = $password } | ConvertTo-Json))
$token = (curl.exe -s -X POST "$base/auth/login" -H "Content-Type: application/json" -d "@$tmp" | ConvertFrom-Json).access_token
$auth  = "Authorization: Bearer $token"     # never print or paste $token anywhere
```

### 2. Upload the invented CV

The body is the file itself (`--data-binary`), not a multipart form, so there is no `-F`.

```powershell
curl.exe -s -X PUT "$base/cv" -H $auth -H "Content-Type: text/plain" `
  --data-binary "@tests\fixtures\cv\alex_example.txt" | ConvertFrom-Json | Select-Object source_format, char_count
```

The reply holds the stored text with the email, phone and links already masked
(a link becomes `[link]`, and so on). The skills were read from it on upload:

```powershell
curl.exe -s "$base/cv/skills" -H $auth | ConvertFrom-Json | Select-Object -ExpandProperty skills
```

### 3. Save Alex's preferences

`PUT` replaces everything, so send all the fields you want.

```powershell
$body = '{"seniority_levels": ["senior", "lead"], "remote_policies": ["remote"], "min_salary": 100000, "salary_currency": "USD", "salary_period": "year"}'
[System.IO.File]::WriteAllText($tmp, $body)
curl.exe -s -X PUT "$base/preferences" -H $auth -H "Content-Type: application/json" -d "@$tmp"
```

### 4. Wait until the scores are ready

Scoring runs in the background and the API only reads stored scores. `state` is `pending` or
`running` while it works and `up_to_date` when it is done. Jobs get their vectors from the
5-minute embedding sweep, so on a fresh seed the first scores can take a few minutes, and only
appear at all with `EMBEDDING_PROVIDER=fastembed` (without it the scores use skills only).

```powershell
do {
  $state = (curl.exe -s "$base/matches/status" -H $auth | ConvertFrom-Json).state
  Write-Host "scoring: $state"
  if ($state -ne "up_to_date") { Start-Sleep -Seconds 15 }
} while ($state -ne "up_to_date")
```

### 5. The ranked list

```powershell
$page = curl.exe -s "$base/matches?limit=10" -H $auth | ConvertFrom-Json
$page.items | ForEach-Object { "{0,3}  {1}  ({2})" -f $_.score, $_.job.title, $_.job.company }
```

`score` is a rank for this CV from 0 to 100, **not** a probability. Expect a surprise on the demo
data: the three short "stub" posts (a headline, a stack and a link) can score 100, because their
whole stack is on Alex's CV and a list-style stub has too few English function words to be
judged English, so the embedding is skipped
(`notes: ["not_english"]` in the explanation of step 6). That is the scorer's documented
behaviour on stub posts (`docs/MATCHING.md`, section 3), shown here on purpose, not hidden.

Jobs that fail one of Alex's
hard preferences are capped at 30 and hidden unless you add `&include_filtered=true`. Read
`docs/MATCHING.md` (sections 10 and 12) for how weak this ranking is on the evaluation pool.

### 6. One explanation

```powershell
$id = $page.items[0].job.id
curl.exe -s "$base/matches/$id" -H $auth | ConvertFrom-Json | ConvertTo-Json -Depth 8
```

The explanation lists the job's skills that Alex has and lacks, each hard filter with the values it
compared, the two score components, the weights and a sentence per note. It never holds CV text.

### 7. Re-score on request

Normally a CV, skills or preferences change re-scores by itself. To ask again by hand:

```powershell
curl.exe -s -X POST "$base/matches/rescore" -H $auth | ConvertFrom-Json | Select-Object status
```

`queued`, `already_pending` or `already_running`. Use step 4's loop to wait for `up_to_date`.

### 8. Clean up

```powershell
curl.exe -s -X DELETE "$base/cv" -H $auth -o NUL -w "%{http_code}`n"   # 204: the CV and its matches are gone
Remove-Item $tmp
uv run python -m scripts.seed_demo --reset                              # drops the demo user and its posts
```

## Follow a company: `POST /sources` with `company_board`

A company's public jobs page on Greenhouse, Lever or Ashby is a source like an RSS feed: it is synced
on the same schedule and its posts go through the same extraction and scoring.

```bash
curl -s -X POST "$BASE/sources" -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"type": "company_board", "name": "Acme",
       "config": {"url": "https://jobs.lever.co/acme",
                  "title_words": ["engineer", "developer"],
                  "location_words": ["remote", "EMEA"]}}'
```

- **`url`**: the jobs page, or one job on it, at `boards.greenhouse.io`, `job-boards.greenhouse.io`
  (also their `.eu.` addresses), `jobs.lever.co`, `jobs.eu.lever.co` or `jobs.ashbyhq.com`. It is
  stored as the page's own address. Any other address, a company's own site included, is
  `422 invalid_config`.
- **`title_words`, `location_words`** (optional, at most 20 of 50 characters): a post is stored only
  if its title has one of the first and its location one of the second. An empty list lets
  everything pass. Whole words, ignoring case, a plural "s" allowed: `java` does not find
  "JavaScript", `full stack` also finds "Fullstack". The location includes "Remote", "Hybrid" or
  "On-site" where the site says so.
- At most the 200 newest matching posts are read per sync. `PATCH /sources/{id}` with a new `config`
  changes the words (the whole `config` is replaced); posts already stored stay.
- The same company on the same site twice is `409 duplicate_source`, whatever the words.
- A company that does not exist is found out by the first sync: `last_error` says so.
