# Showing the dashboard over a tunnel

For the owner who wants a reviewer to try the dashboard for an hour without hosting anything.
Windows PowerShell commands; Docker Desktop and Compose 2.24 or newer.

This runs a **second copy of the stack on your own machine** and lets one reviewer reach its
dashboard through a temporary public address. It is for showing the project for a short while. It
is not hosting: when you stop it, the address stops working. A server with a domain name is a
separate step (`docs/DEPLOYMENT.md`).

## What you are agreeing to

- **A reviewer's CV lands on your machine.** If someone signs in and uploads a CV, its (masked)
  text is stored in this stack's database on your computer, and stays there until you delete the
  stack. Tell reviewers to upload **the invented CV** (`tests/fixtures/cv/alex_example.txt`) or
  none, and never a real one. The same goes for notes and email drafts they write on the board.
- **Cloudflare sees the traffic.** A tunnel passes every request through Cloudflare's servers,
  including sign-in passwords, in plain text on their side. Use it for demo data and a demo
  account only, never for anything you care about. Cloudflare describes quick tunnels as meant for
  testing and development, so expect no uptime promise; read their current terms before you rely on
  one.
- **Your machine is reachable while the tunnel is open.** Only the dashboard's port is published
  and only on `127.0.0.1`; the tunnel program is what connects the outside to it. A signed-in
  person can also add a feed address, and your machine will fetch it (through the same address
  checks as everywhere, which refuse private and internal addresses). Open the tunnel only while
  you are watching it.
- **Opening the tunnel is always a manual step.** Nothing in the repository installs or starts a
  tunnel program; you do both yourself.

## What is different from development

`docker-compose.demo.yml` is an overlay on `docker-compose.yml`. It runs the same images' code with
`ENV=production` (so the app refuses weak settings), no language model, sign-up closed, its own
database password, its own project name (`remote-job-radar-demo`, so its volume is separate) and its
own image names. The API is not published at all, and the dashboard listens on
`127.0.0.1:3200`, not 3000.

## 1. Settings

```powershell
Copy-Item .env.demo.example .env.demo
```

Open `.env.demo` and replace each `REPLACE_ME` with a random value (the file says how). It is
ignored by git. It is a different file from `.env`, which this stack never reads.

## 2. Start the stack

Always give the project name and both files, so nothing touches the development stack:

```powershell
$demo = "-p", "remote-job-radar-demo", "-f", "docker-compose.yml", "-f", "docker-compose.demo.yml", "--env-file", ".env.demo"
docker compose @demo up --build -d
```

The first build takes a while (it downloads the embedding model into the image once). Check that
everything is healthy with `docker compose @demo ps`.

## 3. Load the invented data

```powershell
docker compose @demo run --rm tools
```

This runs `scripts.seed_demo` against this stack's database and prints the demo account's password
**once**. Write it down. **Never** add `--demo-password`: that password is public.

Scores need a CV. After the sweep has embedded the jobs (up to 5 minutes), sign in as the demo
account and upload `tests/fixtures/cv/alex_example.txt` on the CV page, so a reviewer sees a ranked
list at once.

## 4. Open the tunnel (you do this)

Install Cloudflare's `cloudflared` yourself (see Cloudflare's current instructions), then:

```powershell
cloudflared tunnel --url http://127.0.0.1:3200
```

It prints an address like `https://something.trycloudflare.com`. The dashboard only accepts
sign-ins from the one address it was told, so tell it, which recreates only the web service:

```powershell
$env:DEMO_APP_ORIGIN = "https://something.trycloudflare.com"
docker compose @demo up -d web
```

Send the reviewer the address and the demo account's email and password, in a private message, not
on a public page. The address changes every time you open a tunnel.

## 5. Stop everything afterwards

Close the tunnel with Ctrl+C, then delete the stack **and its data** (the `-v` removes the database
volume, with anything a reviewer stored):

```powershell
docker compose @demo down -v
Remove-Item Env:DEMO_APP_ORIGIN
docker ps -a --filter "name=remote-job-radar-demo"       # should list nothing
docker volume ls --filter "name=remote-job-radar-demo"   # should list nothing
```

Never run `down -v` without `-p remote-job-radar-demo` (it is inside `$demo`): without it you would
be pointing at the development stack and its volume.

## Other accounts

To give someone their own sign-in, run
`docker compose @demo run --rm tools python -m scripts.create_user someone@example.com`. Such an
account starts empty: the demo posts belong to the demo account.

## If something looks wrong

- **Sign-in is refused:** `DEMO_APP_ORIGIN` does not equal the address in the browser, or `web` was
  not recreated after you set it.
- **The stack will not start, naming a setting:** production mode refuses weak values; the message
  says which one.
- **No scores:** check there is a CV and give the sweep up to 5 minutes (`docker compose @demo logs worker-embed`).
