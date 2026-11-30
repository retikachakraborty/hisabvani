# HisabVani

HisabVani is a multilingual, voice-first bookkeeping app for small Indian shops. It helps shopkeepers record sales, purchases, expenses, customer credit and supplier payables without relying on handwritten ledgers or typing every transaction.

## Features

- Record and review transactions, customers, suppliers and inventory.
- View khata balances, dashboard summaries, reports and exports.
- Use voice to describe a transaction in supported languages. The app transcribes speech, prepares a transaction proposal, asks for clarification when needed, and saves it only after confirmation.
- Use manual transaction entry and the other bookkeeping screens when voice AI is not configured.
- Keep a local database in a persistent Docker volume during development.

## Stack and architecture

- **Frontend:** React, TypeScript, Vite and Tailwind CSS.
- **Backend:** FastAPI and SQLAlchemy, with a REST API under `/api`.
- **Voice AI:** Groq Whisper (`whisper-large-v3-turbo`) for transcription and Groq LLM (`openai/gpt-oss-120b`) for transaction extraction.
- **Local database:** SQLite, stored in the Docker volume `hisabvani-data`.
- **Production database:** Supabase PostgreSQL, accessed by the backend through SQLAlchemy and the PostgreSQL Transaction Pooler.

The browser talks to the FastAPI backend. The backend owns database access and calls Groq for AI voice features. The frontend does not connect directly to Supabase.

## Prerequisites

- Docker Engine and the Docker Compose plugin.
- For running frontend tests/build outside Docker: Node.js and npm (the repository includes `frontend/package-lock.json`).
- A Groq API key only if you want live AI transcription and extraction.

## Local setup and startup

From the repository root, optionally create a local environment file:

```bash
cp .env.example .env
```

Set `GROQ_API_KEY` in `.env` to enable live voice AI. Leave it blank for basic startup; manual bookkeeping and non-AI functionality remain available. Do not commit `.env` or place secrets in frontend variables.

Start the app with the required one-command workflow:

```bash
docker compose up --build
```

Compose uses SQLite at `/data/hisabvani.db` inside the persistent `hisabvani-data` volume, independently of the `DATABASE_URL` example value. It exposes:

- Frontend: <http://localhost:5173>
- Backend: <http://localhost:8000>
- Interactive API documentation: <http://localhost:8000/docs>
- Health check: <http://localhost:8000/health>

Stop the services with `Ctrl+C`. To stop and remove the containers later, use `docker compose down`. Do not use `docker compose down -v` if you need to preserve the local database volume.

## Environment variables

The root `.env.example` is the Compose environment template. Copy it to `.env` and set values locally as needed:

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | Database URL for non-Compose/backend deployment. The example uses SQLite. Compose explicitly uses its persistent SQLite volume. |
| `GROQ_API_KEY` | Optional Groq credential; required for live AI voice transcription and extraction. |
| `GROQ_WHISPER_MODEL` | Groq transcription model; defaults to `whisper-large-v3-turbo`. |
| `GROQ_EXTRACTION_MODEL` | Groq transaction extraction model; defaults to `openai/gpt-oss-120b`. |
| `VITE_API_BASE_URL` | Browser-reachable base URL for the FastAPI backend. Local default: `http://localhost:8000`. |

Only variables prefixed with `VITE_` are made available to frontend code. Never put database credentials or the Groq key in a `VITE_` variable.

## Supabase PostgreSQL production configuration

For a Vercel backend deployment, set `DATABASE_URL` in the backend project's environment settings to the Supabase **Transaction Pooler** connection URI (normally port `6543`) and require SSL. Supply the URI through the hosting provider's secret environment-variable UI; do not commit it or paste it into the frontend. The backend normalizes PostgreSQL URLs for its psycopg 3 SQLAlchemy driver and uses serverless-safe connection settings.

If moving existing local records to Supabase, follow the one-time migration guide: [backend/MIGRATING_TO_SUPABASE.md](backend/MIGRATING_TO_SUPABASE.md). The migration requires an empty destination and preserves the source SQLite database.

## Tests and production build

Frontend checks run from the frontend directory:

```bash
cd frontend
npm ci
npm test
npm run build
```

Run the backend test suite in the backend Docker image from the repository root. The alternate test database path avoids using the Compose data volume:

```bash
docker compose run --rm \
  -v ./backend/tests:/tests \
  -e PYTHONPATH=/app \
  -e DATABASE_URL=sqlite:////tmp/hisabvani-tests.db \
  backend pytest -q /tests
```

## Vercel deployment overview

The repository contains a frontend Vite app in `frontend/` and a FastAPI entry point at `backend/index.py`. Deploy them as separate Vercel projects, using those directories as their respective project roots. Configure the frontend project's `VITE_API_BASE_URL` to the deployed backend's browser-accessible base URL. Configure the backend project's `DATABASE_URL` with the Supabase Transaction Pooler URI and optionally `GROQ_API_KEY` for AI voice features. Set backend environment variables in Vercel's project settings for each deployment environment. The backend currently allows localhost and `https://hisabvani-delta.vercel.app` in CORS; update the allowed origins in `backend/app/main.py` if the frontend uses a different domain.

Vercel deployment URLs depend on the project's Vercel configuration and assigned domains; they are not fixed by this repository.
