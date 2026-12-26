# Twiggy Genie repository fixes

## Fixed

- Added a startup schema migration for `order_confirmations.high_value_approved_at` on SQLite and PostgreSQL. Existing databases are upgraded additively; existing order/cart/user rows are not deleted.
- Added regression tests for migration of an older database, idempotent migration, and the normal `init_db()` startup path.
- Updated the Genie chat tool loop so an MCP tool error is returned to Gemini for a final user-facing explanation without enabling more tool calls in that same request. Repeated identical failed calls are also not re-executed.
- Added `pytest.ini` so normal pytest runs collect the actual test suite under `tests/`, not standalone Gemini/MCP smoke scripts at the repository root.
- Corrected the README test command and documented local configuration/database migration behavior.
- Updated `.gitignore` to ignore environment-specific `.env.*` files while keeping `.env.example` tracked.

## Validation

- `python -m compileall -q app tests` — passed.
- `python -m pytest -q -p no:cacheprovider` — 35 passed.
- Applied the migration to a copy of the uploaded SQLite database. The approval column was added and row counts for users, carts, orders, and confirmations remained unchanged.

Live Gemini/MCP requests were not run in this review environment because the MCP and Gemini packages were not available and package installation was blocked by unavailable network access. They remain listed in `requirements.txt` for the user's environment.

## Important

The supplied archive contained a real `.env` file and a `.venv` directory. The replacement archive deliberately excludes both, as well as `twiggy.db` and runtime caches. Keep your local `.env` file out of GitHub and shared ZIPs. Consider rotating the Gemini API key that was present in the uploaded `.env`.
