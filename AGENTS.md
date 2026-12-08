# HK Pulse — Cross-Agent Engineering Guide (`AGENTS.md`)

This repository is collaboratively developed by multiple AI coding agents (**Codex**, **Antigravity**, **Claude Code**, **Cursor**, and **Carlos Cloud Telegram Bot**).

## 1. Mandatory Handoff Protocol (Read & Write Every Session)

1. **Before writing any code**: Always read [`HANDOFF.md`](./HANDOFF.md) first to understand the current production state, latest changes, known gotchas, and next queued tasks.
2. **Before finishing your session**:
   - Run verification (`python3 -m py_compile app.py` and `/api/snapshot` check).
   - Update [`HANDOFF.md`](./HANDOFF.md) with:
     - Timestamp (`UTC+08:00` HKT) and which agent you are.
     - Exact files changed and behaviour verified.
     - Any new issues or next recommended steps.
   - Commit and push to `main` (or open a Pull Request if working on a feature branch), and redeploy Cloud Run if backend/frontend changed.

## 2. Architecture & Tech Stack

- **Backend (`app.py`)**: Python 3.12 + FastAPI + `httpx`. Aggregates 7 keyless Hong Kong government/public APIs concurrently with in-memory TTL caching and startup pre-warming (`lifespan`):
  - HKMA Open API (Aggregate Balance, HIBOR 1M/O/N, TWI, USD/HKD spot)
  - ImmD Daily Passenger CSV + Live Control Point Queues
  - Transport Dept TDAS Route Speeds + Carpark Vacancy
  - MTR Next Train Schedule
  - HKO Weather + Warnings & EPD AQHI
  - HA Public Hospital AED Wait Times (`aedwtdata2-tc.json`)
- **Frontend (`static/index.html`)**: Self-contained HTML/CSS/JS using localized vendor libraries in `static/vendor/` (`maplibre-gl` v4.7.1, `chart.js` v4.4.3) and official 18-district boundaries in `static/hk_districts.geojson`.
- **Design Rules (Hallmark Floor)**:
  - Keep all colors and fonts in `:root` CSS variables.
  - No emojis as UI icons, no purple-to-blue gradients, no `transition: all`, no eyebrow/tracked-capital labels, no invented metrics.
  - Preserve `overflow-x: clip`, `:focus-visible` outlines, and `prefers-reduced-motion: reduce`.

## 3. Local Dev & Cloud Run Deploy

- **Run locally**:
  ```bash
  uv run --with fastapi --with uvicorn --with httpx uvicorn app:app --app-dir . --host 127.0.0.1 --port 8099 --reload
  ```
- **Deploy to Google Cloud Run**:
  ```bash
  gcloud run deploy hk-pulse \
    --source=. \
    --project=project-39ceb9e0-80d4-403d-987 \
    --region=us-central1 \
    --allow-unauthenticated \
    --quiet
  ```
