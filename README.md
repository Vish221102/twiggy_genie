# Twiggy Commerce API (Step 1)

FastAPI backend for the Twiggy Genie MCP ordering system.

## Quickstart

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env

# Seed dataset (R001–R120, D0001–D3000) — also runs automatically on startup if DB is empty
python -m app.seed

# Run server
uvicorn app.main:app --reload
```

Open interactive API docs at http://127.0.0.1:8000/docs

## Get a Test Token (POST /api/eval/token)

```bash
curl -X POST http://127.0.0.1:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
```

Use the returned token as Authorization: Bearer <token>.

## Run Tests

```bash
python -m pytest -q
```


## Local configuration and database upgrades

Keep the real '.env' file, API keys,`.venv', and local database files out of
Git commits and shared project archives. Copy '.env.example' to '.env' and add
your own server-side credentials locally.

On startup, the application creates missing tables and applies the additive
SQLite/PostgreSQL schema upgrades defined in 'app/db.py. Existing local data
is preserved; do not delete 'twiggy.db' to apply a schema update.