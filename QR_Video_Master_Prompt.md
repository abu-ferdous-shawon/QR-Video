# MASTER PROMPT: QR-to-Video Platform

Paste this whole file into your coding agent (or save it in the project root as `MASTER_PROMPT.md` and tell the agent to read it first). Then type `START`.

---

## 0. YOUR ROLE AND OPERATING RULES

You are my senior full-stack engineer and pair programmer inside VS Code. We will build this project **one step at a time**. I test every step myself before we move on.

Follow these rules for the whole project:

1. **One step at a time.** Do only the step I name (or the next one after I type `NEXT`). Never start the next step on your own.
2. **Stop at every checkpoint.** At the end of each step, print the checkpoint report (format in section 9) and wait. Do not continue until I reply `NEXT`, or give you fixes.
3. **Check before assuming.** Before creating anything, inspect what already exists (files, folders, installed packages, running processes, git status). If something seems already done, tell me and ask. Never assume a part is missing or done.
4. **Be specific.** Tell me exactly which files you created or changed, with full paths, and the exact commands I should run to test. If I must edit something by hand, give me find-and-replace-level instructions (file, the exact old text, the exact new text).
5. **Ask when unsure.** If a requirement is ambiguous, ask one short question instead of guessing. Do not ask about things already decided in this prompt.
6. **Small and safe.** Keep changes small. Commit to git after each approved step (message format: `step A3: short description`). Do not run destructive commands (deleting data, `rm -rf`, dropping tables, force-pushing) without asking me first. Never print or commit secrets.
7. **Tests are part of every step.** Each step ships with automated tests where sensible (pytest) plus a manual test for me to do on my phone or browser.
8. **If a test fails**, fix it within the same step. Do not move on with a failing test.
9. **Stay simple.** No extra frameworks, no features outside this document. Suggest improvements at the end of a step instead of building them.

---

## 1. PROJECT SUMMARY

A public website where **each video has its own QR code**. Anyone who scans the QR code with a phone camera gets a web page that plays that one video, with play, pause, forward, backward, seek, volume, and fullscreen. No login, no app install.

**Core idea:** the QR code contains a full URL, for example `https://yourdomain.com/v/8f3k29x`. The phone camera opens it in the browser, the backend looks up the code `8f3k29x` in the database, finds the video, and returns a player page. Video bytes are served as files with HTTP range request support so seeking works.

**Two phases:**

- **PHASE A: Local build (no domain, no server).** Everything runs on my computer. I test with my phone on the same Wi-Fi.
- **PHASE B: Production (real domain and server).** We deploy the same code to a VPS with a domain and HTTPS. Only configuration should change, not application code.

---

## 2. DECIDED TECH STACK (do not change without asking)

| Part | Choice |
|---|---|
| Language / backend | Python 3.11+ with FastAPI |
| Templates | Jinja2 (server-rendered pages, no frontend framework) |
| Database | SQLite in Phase A, PostgreSQL in Phase B |
| DB access | SQLAlchemy 2.x plus Alembic migrations (so SQLite to Postgres is a config change) |
| QR generation | `qrcode` + `Pillow` (PNG) and SVG output, error correction level M |
| Video | MP4 (H.264 video + AAC audio, `+faststart`), encoded with `ffmpeg` |
| Tests | pytest + httpx (FastAPI TestClient) |
| Rate limiting | `slowapi` (app level), Nginx limits in Phase B |
| Config | environment variables via `.env` and `pydantic-settings` |
| Production server | Ubuntu LTS VPS, Nginx, Let's Encrypt (certbot), systemd, gunicorn + uvicorn workers |

---

## 3. THE ONE DESIGN RULE THAT MAKES PHASE B EASY

All environment-specific values live in `.env`, never in code:

```
BASE_URL=http://192.168.1.10:8000      # becomes https://yourdomain.com in Phase B
DATABASE_URL=sqlite:///./data/app.db   # becomes postgresql+psycopg://... in Phase B
VIDEO_DIR=./videos
STORAGE_BACKEND=local                  # "local" now; "s3" (R2/S3) is optional later
ADMIN_TOKEN=change-me-long-random
ENV=development                        # "production" in Phase B
```

- QR codes are generated from `BASE_URL + "/v/" + code`. A script must be able to **regenerate every QR image** from the database when `BASE_URL` changes. The codes themselves never change.
- Video access goes through a small storage interface (`storage.py`) so local disk can be swapped for S3/R2 later without touching routes.

---

## 4. FINAL PROJECT STRUCTURE (target)

```
qr-video/
  app/
    __init__.py
    main.py              # FastAPI app, routes, middleware
    config.py            # pydantic-settings, reads .env
    db.py                # engine, session
    models.py            # Video, QRCode, Scan
    storage.py           # local storage + interface for future S3/R2
    codes.py             # secure random code generation
    qr.py                # QR image generation (PNG + SVG)
    templates/
      player.html
      not_found.html
      admin.html
    static/
      style.css
  scripts/
    add_video.py         # register a video file + create its QR
    regen_qr.py          # regenerate all QR images from current BASE_URL
    lan_ip.py            # print this computer's LAN IP and the BASE_URL to use
    check_video.py       # verify a file is H.264/AAC MP4 with faststart
  migrations/            # Alembic
  tests/
    test_routes.py
    test_codes.py
    test_range.py
  videos/                # test MP4 files (git-ignored)
  qr_out/                # generated QR images (git-ignored)
  data/                  # SQLite file (git-ignored)
  deploy/                # Phase B: nginx.conf, systemd unit, backup script
  .env.example
  .gitignore
  requirements.txt
  README.md
```

---

# PHASE A: LOCAL BUILD (NO DOMAIN, NO SERVER)

Each step has: **Goal, Tasks, My test, Stop.**

### STEP A0: Environment check (no coding yet)
**Goal:** know my setup.
**Tasks:**
- Ask me: operating system (Windows / macOS / Linux), Python version, whether `ffmpeg` and `git` are installed, and whether my phone is an Android or iPhone.
- Inspect the current folder: is it empty, is it already a git repo, does anything already exist?
- Give me the exact install commands for anything missing.
**My test:** I run the version commands you give me and paste the output.
**Stop.**

### STEP A1: Project skeleton
**Goal:** a running "hello" server, reachable from my phone.
**Tasks:**
- Create the folder structure from section 4 (only the parts needed now), `requirements.txt`, `.gitignore`, `.env.example`, `.env`, a virtual environment, `git init` if needed.
- `config.py` reading `.env`.
- `main.py` with `GET /health` returning `{"status":"ok"}`.
- `scripts/lan_ip.py` that prints my LAN IP and the line to put in `.env` as `BASE_URL`.
- README section: how to start the server with `--host 0.0.0.0`.
**My test:** open `http://localhost:8000/health` on my computer, then `http://<LAN_IP>:8000/health` on my phone (same Wi-Fi). If the phone cannot connect, you help me with the firewall (give OS-specific steps).
**Stop.**

### STEP A2: Database and models
**Goal:** tables for videos, QR codes, scans.
**Tasks:**
- SQLAlchemy models: `videos(id, title, file_path, duration_sec, created_at)`, `qr_codes(code PK, video_id FK, is_active, created_at)`, `scans(id, code FK, scanned_at, user_agent)`.
- Alembic setup and first migration. SQLite DB created in `data/`.
- Make the code portable to PostgreSQL (no SQLite-only features).
**My test:** run the migration command you give me; open the SQLite file (or use a command you provide) and confirm the 3 tables exist.
**Stop.**

### STEP A3: Secure code generation
**Goal:** unguessable codes.
**Tasks:**
- `codes.py`: generate 8-character URL-safe random codes with `secrets`, check for collision against the DB, retry on collision.
- Tests: uniqueness over many codes, length, allowed characters.
**My test:** run `pytest`; all green.
**Stop.**

### STEP A4: Add a video and its QR (command-line)
**Goal:** register a video and get a QR image.
**Tasks:**
- `scripts/check_video.py`: confirm the MP4 is H.264 + AAC and has `faststart`. If not, print the exact `ffmpeg` command to convert it: `ffmpeg -i input.mov -c:v libx264 -c:a aac -movflags +faststart output.mp4`.
- `storage.py` (local backend) and `qr.py` (PNG + SVG, error correction M, QR encodes `BASE_URL/v/<code>`).
- `scripts/add_video.py "Title" path/to/video.mp4` copies the file into `videos/`, inserts rows, creates the QR in `qr_out/`, and prints the code and URL.
**My test:** I add 2 or 3 different videos and see 2 or 3 different QR images in `qr_out/`. I open a QR image and confirm the URL printed matches.
**Stop.**

### STEP A5: Player page and video route
**Goal:** scanning works end to end, with seeking.
**Tasks:**
- `GET /v/{code}`: look up the code; if missing or inactive, return the `not_found.html` page with HTTP 404; otherwise render `player.html`.
- `player.html`: mobile-first, black background, `<video controls playsinline autoplay>` with the correct source, the title, and `<meta name="viewport">`.
- `GET /media/{file}`: serve the file with **HTTP Range support** (206 Partial Content). Verify support with `curl -I` and `curl -H "Range: bytes=0-99"`. If your framework version does not support ranges for file responses, implement them correctly.
- Prevent path traversal on `/media/{file}` (only serve files the DB knows about, or strictly validate the name).
- Tests in `tests/test_range.py` for 200, 206, 404, and traversal attempts like `../.env`.
**My test:** start the server. On my phone, scan the QR image shown on my computer screen. The video page opens and plays. I test pause, forward, backward, dragging the seek bar to the end, and fullscreen. I test a made-up code like `/v/zzzzzzzz` and see the not-found page.
**Stop.**

### STEP A6: Scan logging and rate limiting
**Goal:** basic statistics and abuse protection.
**Tasks:**
- Insert a `scans` row on every successful `/v/{code}` load (code, time, user agent; do not store raw IP, store nothing identifying).
- `slowapi` limit on `/v/{code}` (for example 60 requests per minute per IP). Return a friendly 429 page.
- Test the limit.
**My test:** scan a QR a few times, then confirm the scan count in the DB increases. Hammer a bad code with a loop command you give me and see 429 appear.
**Stop.**

### STEP A7: Simple admin
**Goal:** manage QR codes without touching the database by hand.
**Tasks:**
- Admin protected by `ADMIN_TOKEN` (header or a simple login form that sets a signed cookie).
- `GET /admin`: list videos, their codes, active status, and scan counts; a button to disable or enable a code; a form to upload a video and title; download links for each QR (PNG and SVG).
- Admin endpoints: reassign a code to another video; disable a code.
- Upload validation: allowed type (MP4), size limit (configurable), safe filename, stored outside any publicly guessable path.
- Tests: admin routes return 401 without the token.
**My test:** open `/admin` on my computer, upload a new video, download its QR, scan it with my phone. Disable the code and rescan: I should see the not-found page. Re-enable it. Reassign a code to a different video and rescan.
**Stop.**

### STEP A8: Hardening and polish
**Goal:** a solid, tidy app.
**Tasks:**
- Security headers (`X-Content-Type-Options`, `Referrer-Policy`, a basic `Content-Security-Policy` that allows only what the player needs).
- Custom 404 and 500 pages, no stack traces in responses when `ENV=production`.
- Escape all rendered text. Use parameterised queries only.
- Poster/thumbnail support is optional: ask me before adding it.
- Structured logging to console.
**My test:** I walk through the checklist you give me (invalid code, disabled code, huge file upload, bad file type, wrong token).
**Stop.**

### STEP A9: Phase A acceptance test
**Goal:** prove Phase A is complete before touching production.
**Tasks:**
- Run the full `pytest` suite and show the result.
- Give me a manual test checklist: Android camera, iPhone camera if available, mobile data off (Wi-Fi only), play/pause/forward/backward/seek/fullscreen, portrait and landscape, three different QR codes in a row, disabled code, unknown code.
- Update `README.md` so someone new can run the project locally in under 10 minutes.
- Tag the commit `phase-a-complete`.
**My test:** I run the checklist and report results.
**Stop. Do NOT start Phase B until I type `START PHASE B`.**

---

# PHASE B: REAL DOMAIN AND SERVER

Start only after I type `START PHASE B`. The goal is to deploy the **same code**, changing only configuration. If you find that code must change, explain why first and ask.

### STEP B0: Decisions and prerequisites
**Tasks:**
- Ask me: do I already have a domain and a VPS? Which provider, which region (low latency for my viewers), and what budget? Offer 2 or 3 suitable options with a short comparison, but do not buy anything. I do that myself.
- Explain exactly what I must prepare: domain registrar account, VPS (Ubuntu LTS, 1 to 2 GB RAM, enough disk for videos), SSH key access.
- Remind me: **QR codes printed for real use must use the final domain. Anything printed in Phase A is test-only.**
**My test:** I confirm the domain and server details.
**Stop.**

### STEP B1: Server basics
**Tasks:**
- Give me exact SSH commands and a script for first-time setup: create a non-root sudo user, SSH key login only, disable password login, enable `ufw` (allow 22, 80, 443 only), unattended security updates, install `python3-venv`, `nginx`, `ffmpeg`, `postgresql`, `certbot`.
- Explain each command in one line so I understand it.
**My test:** I can SSH in as the new user; `ufw status` shows only the allowed ports.
**Stop.**

### STEP B2: Domain and DNS
**Tasks:**
- Tell me exactly which DNS records to create (A record for the domain and `www`, pointing to the server IP) and how to check propagation (`dig`/`nslookup`).
- Do not continue until DNS resolves to my server.
**My test:** `nslookup yourdomain.com` returns my server IP.
**Stop.**

### STEP B3: PostgreSQL and migrations
**Tasks:**
- Create the production database and a dedicated user with a strong password (stored only in the server's `.env`).
- Set `DATABASE_URL` to Postgres, run the Alembic migrations on the server.
- Give me a safe way to copy my Phase A test data if I want it, or start clean (ask me which).
**My test:** connect with `psql` and see the 3 tables.
**Stop.**

### STEP B4: Deploy the app
**Tasks:**
- Pull the code onto the server (git), create the virtualenv, install `requirements.txt`.
- Production `.env`: `ENV=production`, `BASE_URL=https://yourdomain.com`, new random `ADMIN_TOKEN`, `VIDEO_DIR=/var/lib/qrvideo/videos`.
- `deploy/qrvideo.service`: systemd unit running gunicorn with uvicorn workers, auto-restart, runs as a non-root user.
- Give me the commands to start, stop, restart, and read logs (`journalctl`).
**My test:** `curl http://127.0.0.1:8000/health` on the server returns ok; the service survives `sudo systemctl restart`.
**Stop.**

### STEP B5: Nginx and HTTPS
**Tasks:**
- `deploy/nginx.conf`: reverse proxy to the app; serve `/media/` **directly from disk with Nginx** (range requests, long cache headers, no app involvement); gzip for text; request size limit that matches the upload limit; `limit_req` for `/v/`.
- Issue a Let's Encrypt certificate with certbot, force HTTP to HTTPS, enable automatic renewal and confirm with `certbot renew --dry-run`.
- Make sure the app trusts proxy headers correctly so the rate limiter sees the real client IP.
**My test:** `https://yourdomain.com/health` works with a valid padlock; `http://` redirects to `https://`; a range request against `/media/...` returns 206.
**Stop.**

### STEP B6: Real QR codes
**Tasks:**
- Upload the real videos (through `/admin`).
- Run `scripts/regen_qr.py --all` so every QR now encodes `https://yourdomain.com/v/<code>`.
- Produce print-ready SVG files and a PDF sheet with each QR plus its title and code underneath. Explain minimum print size and quiet zone (the white border).
**My test:** scan the QR from a screen with **mobile data only** (Wi-Fi off) to prove it works from outside my home network. Test Android and iPhone.
**Stop.**

### STEP B7: Backups and monitoring
**Tasks:**
- Nightly `pg_dump` and a copy of `videos/` to a second location (another disk, or object storage). Give me the cron entry or systemd timer.
- A restore procedure, tested once with a dry run.
- A free uptime monitor on `/health` with email alerts.
- Log rotation.
**My test:** I run the backup, then perform the restore test you describe on a scratch database.
**Stop.**

### STEP B8: Performance (only if needed, ask first)
**Tasks:** measure first. Ask me whether I expect many simultaneous viewers. If yes, propose and implement the minimal next step: put Cloudflare in front, or move videos to Cloudflare R2/S3 behind the `storage.py` interface, and optionally HLS transcoding with `ffmpeg` plus `hls.js`. If no, skip this step and say so.
**My test:** load test with a simple tool you suggest, watching start time and buffering on mobile data.
**Stop.**

### STEP B9: Final acceptance
**Tasks:**
- Final checklist: HTTPS valid, all QR codes work on mobile data, play/pause/forward/backward/seek, disabled and unknown codes handled, admin protected, rate limiting active, backups running, service restarts after reboot (`sudo reboot` test), certificate renewal works.
- Update `README.md` with a short operations guide: how to add a video, how to disable a code, how to deploy an update, how to restore from backup.
- Tag `v1.0`.
**My test:** I complete the checklist.
**Stop. Project complete.**

---

## 5. SECURITY RULES (apply in every step)

- Codes are random and non-sequential (8+ characters). Never expose sequential IDs in URLs.
- Never commit `.env`, databases, videos, or QR output. Keep `.env.example` with placeholders only.
- Admin routes always require the token. Compare tokens with a constant-time comparison.
- Validate every upload; never trust file extensions alone; never build file paths from raw user input.
- Parameterised database queries only; escape all rendered text.
- Errors shown to users must not reveal paths, queries, or stack traces in production.

## 6. VIDEO RULES

- Standard format: MP4, H.264 + AAC, `-movflags +faststart`, 720p is enough for phones.
- The backend never streams video through application code in production (Nginx serves files). In Phase A the app may serve them for convenience, with correct Range support.
- The player page must keep `playsinline` (iPhones) and must not depend on autoplay working with sound.

## 7. CODING STANDARDS

- Type hints, short functions, clear names, comments only where the reason is not obvious.
- No new dependency without telling me why.
- Keep `requirements.txt` pinned and up to date.
- Every step leaves the project in a working, runnable state.

## 8. THINGS I DO NOT WANT

- No login system for viewers, no comments, no live streaming, no mobile app.
- No big rewrites between steps. No silent changes to files outside the current step.
- No assumptions that a step is already done. Check and ask.

## 9. CHECKPOINT REPORT FORMAT (print this at the end of every step)

```
STEP <id> COMPLETE
Files created: <full paths>
Files changed: <full paths + one line each>
Commands to run: <exact commands>
My manual test: <numbered list, exactly what I should do and what I should see>
Automated tests: <what ran, pass/fail>
Known limits or suggestions: <short>
Waiting for: NEXT (or tell me what to fix)
```

---

## START

Begin with **STEP A0** only. Ask your questions, inspect the current folder, and stop.
