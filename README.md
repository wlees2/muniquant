# MuniQuant

A live monitor for 15 municipal closed-end funds. These funds trade on an exchange, so their price
can drift away from the value of the bonds they hold (NAV). MuniQuant tracks that gap, estimates
what it should be, and flags the funds that look out of line.

Live at [app.muni-quant.com](https://app.muni-quant.com) (choose **View Demo**, no account needed).

![Dashboard](docs/dashboard.png)

This is a published copy of the private repo that runs the site, so its history starts here.
The AI layer is also available as a smaller standalone project:
[muniquant-analyst](https://github.com/wlees2/muniquant-analyst).

## How it works

```mermaid
flowchart LR
    CEF[CEFConnect<br/>price, NAV] --> GHA[GitHub Actions<br/>scheduled jobs]
    YF[Yahoo Finance<br/>volume, dividends] --> GHA
    SEC[SEC EDGAR<br/>coverage, leverage] --> GHA
    GHA -->|authenticated push| API[FastAPI on Railway]
    FRED[FRED<br/>10-year Treasury] --> API
    API <--> DB[(PostgreSQL)]
    API --> UI[React dashboard]
    API <--> Claude[Claude API<br/>AI Analyst chat]
    MCP[MCP server] --> API
```

1. **Ingest.** Weekday jobs collect prices, NAV, volume and distributions. A monthly job reads SEC
   filings for distribution coverage and leverage.
2. **Score.** Each push recomputes two measures per fund:
   - a **z-score**: is the discount unusual against the fund's own past year?
   - a **fair-value residual**: is it unusual given yield, coverage, leverage and volume?
3. **Alert.** An alert needs a z-score beyond ±1.5 on two snapshots in a row. It is then graded
   `watch`, `actionable` or `high_conviction` by how many other signals agree. A fund whose
   discount is an outlier against its peers can't rise above `watch`.
4. **Explain.** The AI Analyst answers questions using eight read-only tools over the same
   endpoints the dashboard uses.

## Design decisions

- **Ingestion runs in GitHub Actions, not on the server.** CEFConnect blocks Railway's IP range.
  Pushes are idempotent, so the retry runs are safe.
- **The fair-value model reports rank, not significance.** With 15 funds and autocorrelated errors,
  R² and t-statistics would mislead, so they are not stored. See
  [`residual.py`](backend/app/ml/residual.py).
- **A model or FRED failure never blocks ingestion.** Each step after the data is saved is isolated.
- **The AI can only read.** It has no tool that writes, so a prompt injection can't change data.
- **Viewers can only read too.** Every write except login, logout and chat needs an admin,
  and demo visitors can't chat either.
  [`test_access.py`](backend/tests/test_access.py) checks every route.

## Where to look

| Path | What it is |
|---|---|
| `backend/app/ml/signal.py` | Z-scores, alert rules and grading |
| `backend/app/ml/residual.py` | Fair-value model |
| `backend/app/api/v1/endpoints/chat.py` | AI Analyst: streaming tool loop, limits |
| `backend/app/ai/tools.py` | The eight read-only tools |
| `backend/app/api/v1/endpoints/signals.py` | Data endpoints and ingestion |
| `backend/scripts/push_to_prod.py` | Daily job |
| `backend/cef_universe.json` | The list of funds |
| `mcp/server.py` | MCP server for Claude Desktop and Claude Code |
| `frontend/src/` | React app, built into `backend/static/app/` |

## Run it locally

Needs Python 3.12.

```bash
cd backend
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env

python -m pytest tests               # no API key needed
python scripts/create_user.py admin --admin
python scripts/backfill_history.py   # one year of real prices, no key needed
uvicorn app.main:app
```

Open http://localhost:8000. The built frontend is included. To change it, run `npm install` and
`npm run build` in `frontend/` (Node 22).

A local copy has price history only. Volume, distributions, coverage, leverage, fair value and
alerts are filled in by the scheduled jobs in production.

## Configuration

| Variable | Purpose |
|---|---|
| `JWT_SECRET_KEY` | Signs login tokens. Production won't start without it |
| `APP_ENV` | Set to `production` when deployed |
| `DATABASE_URL` | Postgres in production, SQLite by default |
| `ANTHROPIC_API_KEY` | AI Analyst chat |
| `CHAT_MODEL`, `SENTIMENT_MODEL` | Optional model overrides (defaults in `backend/app/config.py`) |
| `FRED_API_KEY` | Treasury yield for the fair-value model |
| `GITHUB_DISPATCH_TOKEN` | Lets admins start a data refresh, and sends new-login alerts |
| `DEMO_ENABLED` | Set to `true` to offer a read-only demo on the sign-in page, without AI chat |
| `ADMIN_USERNAME`, `ADMIN_PASSWORD` | Creates the first admin if there are no users |

In the private repo, Railway deploys every push to `main` and a smoke test then checks the live site.
The data workflows here have their schedules removed.

## MCP server

Gives Claude the same eight read-only tools, using your MuniQuant login.

```bash
pip install -r mcp/requirements.txt
claude mcp add muniquant \
  --env MUNIQUANT_USERNAME=<user> --env MUNIQUANT_PASSWORD=<password> \
  -- python /path/to/muniquant/mcp/server.py
```

Set `MUNIQUANT_BASE_URL=http://localhost:8000` to use a local backend.

## Known limits

- SEC filing sentiment (`ml/sentiment.py`, `jobs/daily.py`) is built but not running. It belonged to
  the in-process job that GitHub Actions replaced.
- Coverage is parsed from N-CSR filings whose layout varies by fund family, so it can break.
- Chat rate limits are held in memory and assume one server process.
- Schema changes are startup SQL statements, not a migration tool.

Not investment advice.
