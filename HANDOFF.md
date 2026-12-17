# HK Pulse — Project Handoff & Live State (`HANDOFF.md`)

> **Rule for all AI Agents (Codex, Antigravity, Claude Code, Cursor, Telegram Bot):**
> Read this file before starting work, and update it before finishing your session.

## 1. Live Cloud & Repo Endpoints
- **Production URL (Cloud Run — Hong Kong `asia-east2`)**: `https://hk-pulse-475653816981.asia-east2.run.app`
- **GitHub Repository**: `https://github.com/carloscheung7-commits/hk-pulse` (`main` branch)
- **GCP Project / Region**: `project-39ceb9e0-80d4-403d-987` / `asia-east2` (must stay in Hong Kong so HK gov APIs respond fast without geo-throttling)
- **Local Workspace Path**: `/Users/mac/.gemini/antigravity/scratch/hk-pulse`

## 2. Current Status (Last Updated: `2026-12-17 19:35 HKT` by Antigravity)

### Latest Change (`2026-12-17 19:35 HKT` — Antigravity `web-studio` Redesign)
- **Visual Direction (`DESIGN.md`)**: Rebuilt `static/index.html` using the `web-studio` 5-step workflow inspired by `HISS°`:
  - **4-Mode Kinetic Hero**: Terracotta (`capital` / `CAPITAL`), Butter Yellow (`border` / `BORDER`), Electric Lime (`transit` / `TRANSIT`), and Midnight (`alert` / `ALERT`) full-bleed re-theming with giant background watermarks, 3-font editorial pairing (`Plus Jakarta Sans` + `Instrument Serif` / `Noto Serif TC` + `JetBrains Mono`), and a glassmorphic `PULSE LAB` live Z-score & window switcher.
  - **Nano Banana Asset**: Generated studio-lit 3D Victoria Harbour frosted-glass & titanium monolith at `static/assets/hk-pulse-hero.jpg` with subtle mouse-parallax framing.
  - **Preserved Full Wiring**: Kept 100% of Codex's `/static/atlas/index.html` integration (fixing `setAtlasFilter` & `resetAtlasView` to drive the same-origin iframe `#layer` / `#reset` controls directly) and Telegram Bot's `/api/history` + replay slider + dual Chart.js graphs.
- **Verification**: `python3 -m py_compile app.py`, `unittest tests/test_map_scope.py` (2/2 OK), and full headless browser QA on `127.0.0.1:8102` (desktop `1280x800` + mobile `390x844`, 0 console/network errors, 4-mode switching, atlas filter sync `29 -> 18 -> 29`, history `30d` reload).

### Completed Milestones
1. **Multi-Source Keyless Aggregation (`app.py`)**
   - Concurrent `httpx.AsyncClient` fetchers with TTL caching (`60s` traffic, `120s` weather, `180s` AED, `600s` HKMA/ImmD) and startup background cache pre-warmer (`lifespan`).
   - Integrated 7 official HK public sources:
     - **HKMA**: 90-day Aggregate Balance, 1M & Overnight HIBOR, TWI, USD/HKD spot inside `7.75–7.85` band.
     - **ImmD**: Daily passenger traffic CSV (`2021`–present) + live land border queues (`CPQueueTimeR.json`).
     - **Transport Dept / MTR**: TDAS live corridor speeds & tunnel ETAs (紅隧/東隧/西隧), Carpark vacancy, MTR Next Train.
     - **HKO / EPD / HA**: Live temperature, warnings, AQHI, and 18-hospital AED wait times (`aedwtdata2-tc.json`).
2. **Statistical Engine (`app.py`)**
   - Computes 90-day **Z-Score**, **Percentile Rank**, **MA7 / MA30**, **OLS Trend Slope**, **Weekday vs Weekend comparison**, and **Pearson Correlation ($r$)**.
   - Composite anomaly strip highlights `|Z| ≥ 2` signals (e.g., 1M HIBOR `Z = +3.142` as of `2026-12-08`).
3. **3D Hong Kong Map & Hallmark UI (`static/index.html`)**
   - Built with MapLibre GL JS v4.7.1 + Chart.js v4.4.3 (localized in `static/vendor/` for `<10ms` load) + official 18-district GeoJSON (`static/hk_districts.geojson`).
   - 3D extruded districts colored by anomaly/stress level (red = anomalous high-pressure district, amber = elevated, teal = normal) with hover tooltips for every district, 18 AED hospitals, border ports, and cross-harbour tunnels.
   - Styled under `Nutlope/hallmark` Floor constraints (`:root` tokens, no emojis as icons, no purple-to-blue gradients, `overflow-x: clip`, `:focus-visible`).
4. **Historical Replay & Date Picker (`app.py`, `static/index.html`) — Added `2026-12-08 23:45 HKT`**
   - Backend: Added `fetch_capital_raw()` (400-day warm cache + `choose=end_of_date&from=...&to=...&pagesize=1000` fallback for custom historical dates), `fetch_immigration_raw()` (retaining full 2021–present daily series & `daily_top_ports`), and `GET /api/history?window={30d|90d|1y|custom}&start=...&end=...` while keeping `/api/snapshot` backward-compatible.
   - Frontend: Added Historical Replay & Date Picker control bar (`30 日` / `90 日` / `1 年` presets, `<input type="date">` custom range picker, day-by-day replay slider + `自動回放` play/pause, 4-cell historical readout strip, and Chart.js vertical crosshair plugin synced across both HKMA and ImmD charts).
   - **Pending Verification & Deploy**: Pushed directly to `main` via GitHub API from Telegram Bot (no shell/gcloud runtime available in this environment). Next local session must `git pull`, run `python3 -m py_compile app.py` + `/api/history` & `/api/snapshot` checks, and redeploy Cloud Run (`gcloud run deploy hk-pulse --source=. --project=project-39ceb9e0-80d4-403d-987 --region=asia-east2 --allow-unauthenticated --quiet`).
5. **Cloud Deployment & Cross-Agent Setup**
   - Deployed to Cloud Run (`hk-pulse`) and pushed to GitHub (`carloscheung7-commits/hk-pulse`) with `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, and `HANDOFF.md`.

### Latest Change (2026-12-10 16:54 HKT — Codex)
- Replaced the 3D map in `static/index.html` with the reference SVG atlas (`static/atlas/{index.html,style.css,app.js,live.js,districts.json}`), retaining its basemap, HUD, landmark pins and camera. Only the map payload crosses the same-origin frame boundary; dashboard and replay are unchanged.
- `app.py`: point anomalies are not district anomalies. Affected sites get red rings; a reference AQHI ≥ 7 gets an amber district outline; district hover is neutral. District hit areas are the HAD district polygons clipped to the atlas land geometry.
- Verified `python3 -m py_compile app.py`, both tests in `tests/test_map_scope.py`, and live local dashboard: 18 district hit areas, 29 sites, Tuen Mun Hospital point tooltip and 3 tunnel filter results.

### Previous Change (2026-12-09 HKT — Codex)
- Replaced the external CARTO raster basemap with a locally served Hong Kong-only atlas (`static/hong-kong-atlas.svg`), built from official HAD district boundaries and OSM/OpenFreeMap z11 roads, rail, parks, water and landuse. MapLibre retains the live district GeoJSON layers, red anomaly/amber warning fills, data hover popups, hospital/port/tunnel marker filters, and 3D district geometry. Updated camera to a north-up, lower-pitch atlas view.
- Verification: `app.py` syntax and `git diff --check` passed; production `/api/snapshot` returned 18 districts and 29 markers, and `/static/hong-kong-atlas.svg` returned HTTP 200. Deployed Cloud Run revision `hk-pulse-00002-sn8` (100% traffic) in `asia-east2` on 2026-12-09 HKT.
- Files changed: `static/index.html`, `static/hong-kong-atlas.svg`, `HANDOFF.md`.

### Known Gotchas (Do Not Break)
- `ha.org.hk` returns `403` to default `Python-urllib` User-Agent — always keep a custom `User-Agent` header.
- MapLibre `fill-extrusion-opacity` does **not** support `feature-state` data expressions; keep opacity constant (`0.78`) and apply hover highlights via `fill-extrusion-color` and `line-width`.
- `statistics_on_daily_passenger_traffic.csv` has UTF-8 BOM (`utf-8-sig`) and `DD-MM-YYYY` dates.
- HKMA `er-eeri-daily` FX date field is `end_of_day` (updates with slight lag compared to `daily-figures-interbank-liquidity` which uses `end_of_date`); align FX to nearest prior `end_of_day <= target_date`.

## 3. Backlog / Next Recommended Tasks
- [x] Add **Historical Replay / Date Picker** for ImmD & HKMA 90-day/1-year trends *(pushed to `main`, awaiting local verification + Cloud Run redeploy)*.
- [ ] Add **Traffic CCTV Snapshots** (`data.gov.hk` TD CCTV images) inside tunnel/corridor hover popups.
- [ ] Add **RVD Property Price & Rent Index** panel from `data.gov.hk` for macro housing context.
- [ ] Connect `hk-pulse` `/api/snapshot` anomaly alerts (`|Z| ≥ 2`) to the user's Cloud Run Telegram Bot (`telegram-ai-agent`).
