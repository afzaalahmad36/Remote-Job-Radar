# Demo screenshots and transcripts

**Status:** `01-swagger-overview.png` (a headless browser capture of the page only, so no address bar,
tabs or profile) and the three transcripts `03-matches.txt`, `04-explanation.txt` and `05-seed.txt`
(a real run on 2026-11-24, password redacted) are committed. The terminal PNGs `03` to `05` and
the Swagger response shot `02` below were **not** taken: the transcripts replace the terminal ones,
and the table remains the recipe if you want to add them.

Everything here comes from the **invented** demo data only: the demo account, the 20 invented posts
of `tests/fixtures/demo/demo_jobs.json` and the invented persona Alex
(`tests/fixtures/cv/alex_example.txt`). No real CV, no real feed and no real company appears.

Files are added only after the review checklist below has been done on each one.

## Web app screenshots

`06` to `09` are made by a script, `frontend/e2e/screenshots.spec.ts` (taken 2026-12-08, after the
dashboard redesign, with the embedding model on: scores use the skills and the similarity of the
texts). They show the page alone, scrolled to the top.

With the embedding model on, scores appear only once the demo posts and the CV have been embedded:
right after seeding, wait until `GET /api/v1/matches` returns items before running the script, or
its first page can be an empty list.

| File | What it shows |
|---|---|
| `06-web-matches.png` | The top of the match list, as it comes. The 100s are on posts that list few technologies, all of them on Alex's CV (see the root README, "Matching") |
| `07-web-explanation.png` | One score explained: the best match that is missing a skill |
| `08-web-sources.png` | The sources page with the demo feed |
| `09-web-board.png` | The applications board with the seed script's invented applications, at 1440 px (from 1280 px the six columns fit side by side) |

There is no picture of the CV page: `scripts/check_no_cv_files.py` rejects a CV-named file that is
not code outside `tests/fixtures/cv`, and no exception was made for a screenshot.

To take them again, use a throwaway database with the demo seeded as in the root README, but with
the fixed public password (`uv run python -m scripts.seed_demo --reset --demo-password`). The
script replaces the demo account's CV. Port 3000 must be free, so stop the `web` container
(`docker compose stop web`). Then, in `frontend/` (PowerShell):

```powershell
npm run build
$env:E2E_API_URL = "http://127.0.0.1:8000"
$env:E2E_SCREENSHOTS = "1"
npx playwright test screenshots
```

Go through the review checklist below for each picture before committing it.

## Demo GIF

`demo.gif` (about 2 MB, 22 seconds, 760 px wide, recorded 2026-12-08 with the embedding model on) is the browser's own video of the dashboard, made
by `frontend/e2e/record-demo.mjs`: sign in, the ranked matches, one score explained, the board.
It records the page alone (no address bar, tabs or other windows). The CV page is not opened, for
the same reason as above. The file name must not contain "cv" (`scripts/check_no_cv_files.py`).

To make it again, use a **throwaway** stack (never your own database), with nothing added to the
project's dependencies:

1. Start the stack in its own Compose project and ports, with the web app's `APP_ORIGIN` set to
   its address (for example `http://127.0.0.1:3123`) and the API published on another free port.
   Seed it: `uv run python -m scripts.seed_demo --reset --demo-password` (the database port must be
   published for this; it is the one step that needs it).
2. In `frontend/` (the browser is the one Playwright already installed):

   ```powershell
   $env:DEMO_WEB_URL = "http://127.0.0.1:3123"
   $env:DEMO_API_URL = "http://127.0.0.1:8791"
   $env:DEMO_VIDEO_DIR = "$env:TEMP\demo-video"
   node e2e/record-demo.mjs
   ```

3. Turn the `.webm` into a GIF with a throwaway ffmpeg that is not added to the project:
   `uv run --no-project --with imageio-ffmpeg python -c "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())"`
   prints its path. Then make a palette and use it, 6 frames a second, 760 px wide, 64 colours:

   ```
   ffmpeg -i video.webm -vf "fps=6,scale=760:-1:flags=lanczos,palettegen=max_colors=64:stats_mode=diff" pal.png
   ffmpeg -i video.webm -i pal.png -lavfi "fps=6,scale=760:-1:flags=lanczos[x];[x][1:v]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle" demo.gif
   ```

4. Pull single frames out of the GIF (`ffmpeg -ss 5 -i demo.gif -frames:v 1 frame.png`, several
   times through the clip) and go through the review checklist below on **every** one. A test keeps
   the file small and the README's alt text in place; it cannot see what is in the pictures.
5. Remove the stack with `docker compose -p <project> down -v` (always with `-p`).

## Shot list (API and terminal)

Take these with the stack running (`docker compose up`), the demo seeded
(`uv run python -m scripts.seed_demo`) and Alex's CV uploaded as in the walkthrough in
[../API_EXAMPLES.md](../API_EXAMPLES.md). Save PNGs in this folder with the names below.

| File | Purpose | What to show, and the exact command or page |
|---|---|---|
| `01-swagger-overview.png` | Shows the API surface a reader can try | Browser at `http://localhost:8000/docs`, scrolled to the top, all route groups collapsed. Do **not** click Authorize. |
| `02-swagger-matches.png` | Shows a real ranked response | In Swagger, log in with the demo account through `POST /auth/login`, use the padlock with the access token, run `GET /api/v1/matches?limit=5`. Crop to the response body; **close the Authorize dialog and scroll so no token is visible**. |
| `03-terminal-matches.png` | Shows the PowerShell flow end to end | Terminal started from a neutral folder (see the checklist), running steps 4 and 5 of the walkthrough: the `scoring: up_to_date` loop and the `$page.items \| ForEach-Object ...` list. |
| `04-terminal-explanation.png` | Shows that every score is explained | Step 6 of the walkthrough: `curl.exe -s "$base/matches/$id" -H $auth \| ConvertFrom-Json \| ConvertTo-Json -Depth 8`, showing the matched and missing skills and the filters. Do not echo `$auth` or `$token`. |
| `05-terminal-seed.png` | Shows the demo seed and its guards | `uv run python -m scripts.seed_demo --reset` (the printed password must be hidden or the user reset again afterwards). Shows "Posts with a title after the rules phase: 20 of 20". |

## Transcripts (text, from the same runs)

Next to each terminal shot, save the text of the same run as `.txt` so it can be read, searched and
diffed. Capture from a neutral folder, with the token and password variables never printed:

```powershell
cd $env:TEMP                       # or any folder whose path holds no real name
Start-Transcript -Path .\walkthrough.txt
# ... run the steps of the walkthrough ...
Stop-Transcript
```

`Start-Transcript` writes the user name and the machine name in its header and the host in its
footer: **delete those lines** before copying the file here. Save the cleaned files as
`03-matches.txt`, `04-explanation.txt` and `05-seed.txt`.

## Review checklist (do it for every file, before it is committed)

For each PNG, open it at full size and tick every line. For each `.txt`, search it.

- [ ] **No real CV**: only Alex's invented text; no real name, employer, school or photo.
- [ ] **No real person's name or email**: only `Alex Example`, `demo@example.com` and other
      `@example.com` addresses; no phone number.
- [ ] **No token**: no `Authorization` header value, no `access_token`, `refresh_token` or `$token`
      value; Swagger's Authorize dialog is closed. A token starts with `eyJ`: search for it.
- [ ] **No password**: the demo password printed by the seed script is not visible, or has been
      replaced afterwards with `--reset`.
- [ ] **No `.env`**: no secret key, no API key (`AIza...`), no connection string with a password.
- [ ] **No Windows user name or path**: the terminal prompt and window title do not show
      `C:\Users\<name>`, the file explorer, `$env:USERPROFILE` or the machine name; run from a neutral
      folder.
- [ ] **Browser chrome is clean**: the address bar shows only `localhost:8000` (no other site,
      query with a token or account page), the tab titles are only the Swagger tab, and there are no
      bookmarks, extension icons, profile picture or other open tabs in the shot.
- [ ] **No real feed post**: job titles and companies are the fictional ones of the fixture; no
      real company, no real link (every link is `example.com`).
- [ ] **No other windows**: no notifications, chat, mail, editor tabs with real file names or
      desktop wallpaper in the shot.
- [ ] **Text transcripts**: search for `\Users\`, `eyJ`, `AIza`, `@gmail`, `password` and the machine
      name; each must be absent or be the word in a command that shows no value.
- [ ] **Size and format**: PNG, under about 500 KB each; no EXIF-bearing photo. The GIF: under 3 MB, and every frame
      checked, not only the first (extract frames through the whole clip).

Mechanical help: a unit test (`tests/unit/test_demo_artifacts.py`) fails if a `.txt` transcript in
this folder holds a token, a key, a Windows user path or a Gmail address. It only reads text; the
PNGs still need the human check above.
