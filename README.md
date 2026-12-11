# ShelfPulse

ShelfPulse is a store-execution demo for field representatives and HQ managers. Reps can complete store quests, submit shelf audits with photos and product counts, and track XP and rewards. Managers can review operational summaries, alerts, outlet coverage, transactions, and create quests.

The frontend is a React application built with Vite. The backend is a Django REST Framework API using SQLite by default, JWT authentication, fallback shelf analysis, and simulated M-Pesa payments.

## Requirements

- Python 3.15 or newer
- [uv](https://docs.astral.sh/uv/)
- Node.js and npm

## Run locally (Windows PowerShell)

From the repository root, install the Python dependencies and initialize the database:

```powershell
uv sync
uv run python backend\manage.py migrate
```

In one terminal, start the API:

```powershell
uv run python backend\manage.py runserver 127.0.0.1:8000
```

In a second terminal, start the frontend:

```powershell
Set-Location frontend
npm install
npm run dev
```

Open the local URL printed by Vite (normally `http://localhost:5173`). The API health check is at `http://127.0.0.1:8000/api/health/`.

The frontend uses `http://127.0.0.1:8000/api` by default. To use a different API address, set `VITE_API_URL` in `frontend/.env`, for example:

```dotenv
VITE_API_URL=http://127.0.0.1:8000/api
```

Restart Vite after changing its environment variables.

## Demo data and accounts

To populate the local database with demo outlets, products, quests, audits, and accounts, run:

```powershell
uv run python backend\manage.py seed_shelfpulse
```

This development-only command **wipes existing application data** before reseeding it. It refuses to run when `DJANGO_DEBUG` is false. It creates these demo accounts, all with password `demo1234`:

| Role | Username |
|---|---|
| Field representative | `rep1` |
| Field representative | `rep2` |
| HQ manager | `hq` |

Do not use the demo accounts or development settings for a production deployment.

## Configuration

Backend settings can be supplied through environment variables (or a `.env` file):

| Variable | Purpose |
|---|---|
| `DJANGO_SECRET_KEY` | Django secret key; set a unique secret outside local development |
| `DJANGO_DEBUG` | Enables Django debug mode; defaults to `True` for this demo |
| `AI_ENABLED` | Enables Claude-based shelf analysis when set to `true` |
| `ANTHROPIC_API_KEY` | API key required for Claude analysis |
| `AI_MODEL` | Claude model name |
| `AI_TIMEOUT_SECONDS` | Timeout for AI analysis requests |
| `MPESA_MODE` | Set to `sandbox` for Daraja sandbox STK pushes; otherwise payments are simulated |
| `MPESA_CONSUMER_KEY` / `MPESA_CONSUMER_SECRET` | Daraja sandbox API credentials |
| `MPESA_SHORTCODE` / `MPESA_PASSKEY` | Daraja shortcode and STK passkey |
| `MPESA_CALLBACK_BASE_URL` | Publicly reachable base URL; the API appends `/api/mpesa/callback/<token>/` |
| `MPESA_CALLBACK_TOKEN` | Strong random token used to validate payment callbacks |

Without AI enabled and configured, audit insights use local fallback analysis. Payments are simulated by default. Only successful callbacks credit the HQ reward pool; failed callbacks such as result code `1037` are recorded as failed, and the app does not retry STK pushes automatically. Daraja callbacks require a publicly reachable URL; localhost addresses cannot receive callbacks from Safaricom.

## Useful commands

```powershell
uv run python backend\manage.py check
uv run python backend\manage.py test
```

Frontend commands (run from `frontend`):

```powershell
npm run lint
npm run build
```

## Project layout

```text
backend/       Django API, database migrations, and demo-data command
frontend/      React + Vite user interface
core/          Additional Django management-command package
```
