# Deployment Guide (Windows VS Code + GitHub + Render)

## Part 1: Local Setup on Windows PowerShell

Open VS Code -> **Terminal -> New Terminal** (PowerShell), navigate into `smart-sim-signal-finder`:

```powershell
# 1. Create a Python 3.12 virtual environment (if 3.12 is installed; else use `python -m venv .venv`)
py -3.12 -m venv .venv

# 2. Activate it
.\.venv\Scripts\Activate.ps1

# 3. Install dependencies
python -m pip install --upgrade pip
pip install -r requirements.txt

# 4. Copy the environment template to .env
Copy-Item .env.example .env

# 5. Initialize the SQLite database (real empty coverage tables + official plan URL links)
python migrations/init_db.py

# Optional (TESTING ONLY — clearly marked DEMO rows):
# python migrations/init_db.py --load-demo

# 6. Run automated tests
pytest -v

# 7. Start the website locally
python app.py
```

Open `http://127.0.0.1:5000` in Chrome. (Note: Mobile GPS requires `localhost`/`127.0.0.1` or HTTPS.)

## Part 2: Push to GitHub

```powershell
git init
git add .
git commit -m "Initial commit: Smart SIM Signal Finder"
# Create an empty repository on github.com, then:
git remote add origin https://github.com/<your-username>/smart-sim-signal-finder.git
git branch -M main
git push -u origin main
```

Double-check `.env` and `*.db` are **not** committed (`.gitignore` already excludes them).

## Part 3: Deploy to Render (Blueprint `render.yaml`)

1. Sign in to [render.com](https://render.com/) using GitHub.
2. Click **New + -> Blueprint**.
3. Select your `smart-sim-signal-finder` GitHub repository.
4. Render reads `render.yaml` automatically:
   - Build command: `pip install -r requirements.txt && python migrations/init_db.py`
   - Start command: `gunicorn app:app --bind 0.0.0.0:$PORT`
   - Health check path: `/api/health`
5. Before clicking **Apply**, open **Environment** and add the keys you want:
   - `ADMIN_API_TOKEN` — strong random password (needed for CSV import & moderation)
   - `ROUTING_PROVIDER=ors` and `ORS_API_KEY` — enables real pedestrian routes
   - `COVERAGE_PROVIDER=composite` and `OPENCELLID_API_KEY` — enables OpenCelliD tower lookup
   - `LLM_PROVIDER=gemini` (or `openai_compatible`) and `LLM_API_KEY` — enables live AI chat
   - `DATABASE_URL` — paste your PostgreSQL URL if you want persistent production storage
6. Click **Apply** and wait 2–4 minutes for build + startup.
7. Verify deployment:
   - Open `https://<your-service>.onrender.com/api/health` -> should show `"status": "ok"` and `"database_ok": true`.
   - Open `https://<your-service>.onrender.com/` on your phone -> test HTTPS GPS, PWA install prompt, and voice test.

## Render Filesystem & Free-Tier Caveats
- **Ephemeral disk**: On Render free web services, local SQLite files (`instance/smart_sim.db`) are **wiped on every redeploy or restart**. Use **PostgreSQL** (`DATABASE_URL`) for any data you need to keep permanently (imported CSV coverage records, approved survey points, verified plans).
- **Sleep on inactivity**: Render free web services spin down after 15 minutes idle and take ~30–60 seconds to wake up on the next request.
- **No direct internet = initial load fails**: A Render site needs internet the first time to load & cache the PWA shell. Save your area offline before entering a no-signal zone.

## External Services Summary

| Service | Why Needed | How to Get Key | Verified Free Tier / Cost | Without It |
| --- | --- | --- | --- | --- |
| **OpenRouteService (ORS)** | Pedestrian `foot-walking` routes & turn steps | Sign up at `openrouteservice.org` | Free tier supports walking routes (up to ~40 req/min; check dashboard) | Shows straight-line distance/bearing only; no walking route |
| **OpenCelliD** | Crowdsourced Indian cell tower coordinates | Sign up at `opencellid.org` | Free API token & bulk CSV downloads (rate limits apply) | Database-only search (CSV import & approved surveys) |
| **Google Gemini / OpenAI-compatible LLM** | Live multilingual AI answers | Google AI Studio / OpenAI / Groq / OpenRouter | Varies by provider (free quotas may change) | Automatically uses honest local multilingual FAQ fallback |
| **Render PostgreSQL** | Persistent DB surviving restarts | Render Dashboard -> New PostgreSQL | Free/paid plans vary (check Render pricing; free PG expires after trial window) | SQLite works locally, resets on Render deploys |
| **OpenStreetMap Tiles** | Interactive map display | Public tile server (attribution required) | Free for light use; no bulk offline scraping | Map background fails offline; coordinates/arrow remain usable |
