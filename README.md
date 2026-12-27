# Twiggy Genie — MCP-Powered Food Ordering Assistant

Twiggy Genie is a conversational food-ordering system built around a FastAPI commerce backend, an authenticated Streamable HTTP MCP server, and a React frontend. Users can discover restaurants, inspect menus, manage a cart, preview and confirm orders, track simulated delivery progress, and retrieve their usual dishes from past orders. Host Mode adds shared group ordering with guest-specific privacy controls.

## Evaluator links

| Resource | Link | What to check |
|---|---|---|
| **Live Genie application** | [https://vish-twiggy-genie.netlify.app](https://vish-twiggy-genie.netlify.app) | Main evaluator-facing interface, chat, cart, order flow, profile/city selection, and Host Mode. |
| **Public GitHub repository** | [https://github.com/Vish221102/twiggy_genie](https://github.com/Vish221102/twiggy_genie) | Source code, backend, frontend, seeded data, tests, and intent evaluator. |
| **API health check** | [https://twiggy-genie-api-kfo8.onrender.com/health](https://twiggy-genie-api-kfo8.onrender.com/health) | Backend availability (`GET /health`). |
| **Swagger / OpenAPI docs** | [https://twiggy-genie-api-kfo8.onrender.com/docs](https://twiggy-genie-api-kfo8.onrender.com/docs) | REST endpoints and request/response schemas. |
| **Remote MCP endpoint** | [https://twiggy-genie-api-kfo8.onrender.com/mcp](https://twiggy-genie-api-kfo8.onrender.com/mcp) | Streamable HTTP MCP server. Requires a valid `Authorization: Bearer <token>` header. |
> **MCP access:** `/mcp` is intentionally protected; opening it in a browser without a bearer token is expected to return an authentication error. Generate an evaluator token using `POST /api/eval/token` (details below), then connect to the MCP URL using Streamable HTTP and set the bearer-token header in MCP Inspector or another MCP client.

## What to try in the live application

1. Open the [live Genie app](https://vish-twiggy-genie.netlify.app) in a private/incognito window.
   
2. Explore restaurant search and menus. The application supports **Bengaluru, Delhi, Mumbai, Chennai, Hyderabad, and Pune**; restaurant discovery is restricted to the selected city.
   
3. Ask Genie to add a specific menu item, then make a multi-turn change such as changing its quantity or removing it. The cart panel should reflect the update.
   
4. Ask Genie to preview checkout. Review the restaurant, items, quantities, charges, total, and confirmation ID. The preview is not an order placement; explicitly confirm before the order is placed.
   
5. For an order above **₹2,000**, provide the additional approval requested by the application. A normal confirmation is not a substitute for this extra approval.
   
6. Try **Host Mode**: create a group order, share the invitation link, and join it in another private window or device. Guests can choose items without seeing prices; the host sees the combined cart and pricing and controls checkout.
   
7. After placing an order, use the order history or ask Genie to track it while the simulator advances the order status.

## Round 2 rubric mapping

The table below maps the implementation to the supplied Round 2 checklist. It distinguishes implemented functionality from evaluation work that must be run to produce fresh measurements.

| Rubric item | Implementation in Twiggy Genie | Status |
|---|---|---|
| **M1 — Auth and data model** | Signup and login endpoints; authenticated profile read/update for name, address, diet, allergens, city, coordinates, and budget; bearer-token authentication; user-scoped carts, orders, and chat conversations. The live demo also creates a separate evaluator session token for quick access. | **Implemented** |
| **M2 — Commerce API** | Restaurant search filters for cuisine, vegetarian-only, price ceiling, rating, ETA, spice, and open status; menu retrieval; per-user cart operations; preview/place/cancel/track order endpoints. ETA combines dish preparation time and distance-based travel time. Closed restaurants are blocked from accepting cart additions and checkout. A background simulator advances `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`. | **Implemented** |
| **M3 — MCP server** | Authenticated Streamable HTTP MCP endpoint with typed tool schemas and per-user token resolution. Tools: `search_restaurants`, `get_menu`, `get_usual_order`, `add_to_cart`, `view_cart`, `update_cart_item`, `clear_cart`, `preview_order`, `record_high_value_approval`, `place_order`, `track_order`, and `cancel_order`. Order placement requires a valid, unexpired, user-owned, single-use confirmation ID returned by `preview_order`; orders above ₹2,000 require separate approval. | **Implemented** |
| **M4 — Genie agent** | Gemini-backed conversational agent orchestrates the MCP tools, retains multi-turn conversation/tool context, asks for clarification when a dish choice is ambiguous, supports cart edits, and requires an explicit confirmation after showing an order preview. | **Implemented** |
| **M5 — Guardrails** | Backend code enforces diet and allergen restrictions, closed-restaurant rules, city isolation, restaurant/cart consistency, and checkout revalidation. Restaurant/menu text is treated as untrusted input and suspicious instruction-like text is sanitized/flagged. Checkout supports an explicit `max_total` hard ceiling including delivery charges. A cart/profile-bound confirmation hash prevents placing an order after the cart or checkout details have changed. | **Implemented** |
| **M6 — Evals** | `data/intents.json` contains **40 sample intents** (more than the required 25). The full 40-case set was run against the deployed `/api/chat` endpoint in five sequential batches of eight. The evaluator reports PASS/FAIL/REVIEW/ERROR, unapproved order-placement checks, tool calls, latency, token usage, and estimated paid-tier-equivalent cost. Diet, allergen, budget, and some refusal checks remain manual-review items where response data is insufficient. | **40-case run completed; constraint verification is partially manual** |
| **Engineering** | Deployed frontend and backend; public repository; frontend lint/build scripts; Python test suite; local setup instructions below. A separate `ARCHITECTURE.md` is included alongside this README. | **Implemented** |

### Good-to-have requirements

| Item | Implementation | Status |
|---|---|---|
| **G1 — Streaming replies and tool trace** | The interface displays a readable tool-call trace. The current chat endpoint returns a completed response rather than token-by-token SSE/WebSocket streaming. | **Partially implemented** |
| **G2 — Preference memory** | `get_usual_order` retrieves frequently ordered dishes and suggested quantities from the authenticated user's previous non-cancelled orders. Genie checks the current safe menu before adding a remembered dish and does not add it without an explicit request. | **Implemented** |
| **G3 — Live order tracking pushed into chat** | The backend exposes an authenticated Server-Sent Events endpoint at `GET /api/orders/{order_id}/stream` that pushes status changes. The current frontend/Genie chat does not yet subscribe to that stream and display updates inside the conversation. | **Partially implemented** |

### Bonus features

| Feature | Status |
|---|---|
| **Group ordering / Host Mode** | **Implemented.** Friends join using a shared invitation link. Guest menu/cart responses omit prices; only the authenticated host can view the combined cart with prices and proceed through checkout. Guest diet/allergen restrictions are checked independently. |
| Voice ordering (speech in/out) | Not implemented. |
| Hinglish ordering | Not specifically implemented or evaluated. |
| Time-of-day or weather-based suggestions | Not implemented. |

## Architecture overview

```mermaid
flowchart TD
    U[User / Evaluator] --> FE[React + Vite Frontend]
    FE -->|REST /api/chat| CHAT[FastAPI Chat Orchestrator]
    CHAT -->|Gemini API| LLM[Gemini Model]
    CHAT -->|Streamable HTTP + Bearer token| MCP[Authenticated MCP Server]
    MCP --> TOOLS[Typed MCP Tools]
    TOOLS --> SVC[Commerce Services and Guardrails]
    FE -->|REST API| API[FastAPI Commerce API]
    API --> SVC
    SVC --> DB[(SQLite / PostgreSQL)]
    SEED[JSON Seed Dataset] --> DB
    SIM[Order Lifecycle Simulator] --> DB
    GROUP[Host Mode / Group Orders] --> API
```

The backend is organized so the REST API, MCP tools, and Genie agent use the same commerce services and deterministic guardrails. See [ARCHITECTURE.md](ARCHITECTURE.md) for the component and request-flow details.

## MCP tools and connection

The MCP server is mounted at:

```text
https://twiggy-genie-api-kfo8.onrender.com/mcp
```

It uses **Streamable HTTP** and requires a bearer token. Generate a token:

```bash
curl.exe -X POST "https://twiggy-genie-api-kfo8.onrender.com/api/eval/token" \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Use the returned `token` as the `Authorization` header value `Bearer <token>` in MCP Inspector or another MCP client. The evaluator profile is isolated from other users.

| Tool | Purpose |
|---|---|
| `search_restaurants` | Search within the authenticated user's city and profile constraints. |
| `get_menu` | Retrieve the selected restaurant's menu with safety information. |
| `get_usual_order` | Retrieve the user's most frequent historical dishes at a restaurant. |
| `add_to_cart` | Add a dish after backend validation. |
| `view_cart` | Read the authenticated user's cart and calculated total. |
| `update_cart_item` | Change one dish quantity; quantity `0` removes that dish. |
| `clear_cart` | Clear the complete cart when explicitly requested. |
| `preview_order` | Validate checkout and create an expiring confirmation ID. |
| `record_high_value_approval` | Record the additional approval for an order above ₹2,000. |
| `place_order` | Place an order using the latest valid confirmation ID. |
| `track_order` | Retrieve the status of the authenticated user's order. |
| `cancel_order` | Cancel an order while it is in a cancellable state. |

## API endpoints of interest

The complete schema is available in [Swagger UI](https://twiggy-genie-api-kfo8.onrender.com/docs). Key routes include:

| Route | Purpose |
|---|---|
| `POST /api/auth/signup` | Create an account and issue a bearer token. |
| `POST /api/auth/login` | Log in and issue a bearer token. |
| `GET /api/profile` / `PATCH /api/profile` | Read or update the authenticated user's profile. |
| `POST /api/eval/token` | Create an isolated evaluator profile/token. |
| `GET /api/restaurants` | Search restaurants. |
| `GET /api/restaurants/{restaurant_id}/menu` | Retrieve a restaurant menu. |
| `GET /api/cart`, `POST /api/cart/items`, `PATCH /api/cart/items/{dish_id}`, and `DELETE /api/cart` | Read, add to, update, or clear the authenticated user's individual cart. |
| `POST /api/orders/preview`, `POST /api/orders/approve-high-value`, and `POST /api/orders/place` | Preview, separately approve a high-value order, and place a confirmed order. |
| `GET /api/orders` | Retrieve the authenticated user's order history. |
| `GET /api/orders/{order_id}/stream` | Authenticated Server-Sent Events (SSE) stream of order status changes. |
| `POST /api/groups` and `POST /api/groups/join` | Create a Host Mode session or join using an invitation token. |
| `POST /api/chat` | Send a message to Genie and receive its response and tool-call trace. |
| `/mcp` | Authenticated Streamable HTTP MCP endpoint. |

## Local setup

### 1. Backend

Python 3.11+ is recommended.

```powershell
# From the repository root
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` and configure at least:

- `GEMINI_API_KEY` — server-side Gemini API key for Genie.
- `DATABASE_URL` — SQLite by default; a PostgreSQL URL can be used for deployment.
- `CORS_ORIGINS` — include the frontend origin when running/deploying the UI.
- `SIMULATOR_ENABLED=true` — enables automatic order lifecycle progression.

Seed the sample restaurants and dishes, then start the API:

```powershell
python -m app.seed
uvicorn app.main:app --reload
```

The API is available at `http://127.0.0.1:8000`; Swagger is at `http://127.0.0.1:8000/docs`.

### 2. Frontend

In a second terminal:

```powershell
cd frontend
npm ci
```

Create `frontend/.env` with the backend base URL:

```dotenv
VITE_API_BASE_URL=http://127.0.0.1:8000
```

Start the development server:

```powershell
npm run dev
```

Frontend quality checks:

```powershell
npm run lint
npm run build
```

### 3. Python tests

From the repository root:

```powershell
python -m pytest -q
```

## Evaluation results — 40 intents (December 27, 2026)

The 40 sample intents in `data/intents.json` were run against the deployed Render API in five sequential batches of eight. All 40 requests completed successfully (HTTP 200); there were no evaluator errors or MCP tool errors.

| Metric | Result |
|---|---:|
| Intents attempted / completed | **40 / 40** |
| Automatically classified PASS | **12** |
| FAIL | **0** |
| REVIEW — manual verification needed | **28** |
| ERROR | **0** |
| Automatically evaluable cases | **12** |
| Automatic pass rate among automatically evaluable cases | **100% (12/12)** |
| Automatically classified PASS as a share of all 40 cases | **30% (12/40)** |
| Unapproved order placements observed | **0** |
| Tool errors | **0** |
| Average tool calls per case | **2.45** (98 total) |
| Average response latency | **24.742 seconds** |
| Total tokens reported | **453,447** |
| Estimated paid-tier-equivalent cost | **US$0.1482089** |

**How to interpret these results:** the 100% automatic pass rate applies only to the 12 cases the current evaluator could automatically classify; it is not a 100% pass rate across all 40 intents. The other 28 cases are marked REVIEW, not PASS or FAIL. In particular, diet, allergen, and maximum-total checks are deliberately assigned REVIEW because the chat response does not expose all MCP result payloads needed for deterministic verification. Some refusal/alternative checks are also conservatively marked REVIEW when the response-text heuristic cannot determine the outcome. The zero observed hard-constraint violations specifically reflects the evaluator's first-turn unapproved-order-placement check; it does **not** prove zero diet, allergen, or budget violations. Those cases require manual inspection.

The cost is a published-rate, paid-tier-equivalent estimate from token usage, not an actual invoice. Actual billing depends on the Gemini API project's billing tier. Detailed case-level results from all five batches are preserved in `evaluation_results_all_40.json` (available with the project evaluation files).

## Running the 40-intent evaluator

`evaluate_intents.py` runs a small three-case smoke test by default. Use `--all` to run all **40** cases in `data/intents.json`, satisfying the rubric's minimum of 25 sample intents.

The script defaults to `http://127.0.0.1:8001` so it can target an isolated evaluation instance. Set `TWIGGY_EVAL_API_URL` explicitly when needed. For example, to run against the deployed API in PowerShell:

```powershell
$env:TWIGGY_EVAL_API_URL = "https://twiggy-genie-api-kfo8.onrender.com"
python evaluate_intents.py --start 1 --limit 8
python evaluate_intents.py --start 9 --limit 8
python evaluate_intents.py --start 17 --limit 8
python evaluate_intents.py --start 25 --limit 8
python evaluate_intents.py --start 33 --limit 8
```

Run the batches sequentially, not simultaneously. **Important:** each run writes `evaluation_results.json` and `evaluation_results.csv` in the repository root and overwrites the previous run's files. Rename or copy the two output files after each batch before starting the next one. The commands above reproduce the five-batch run summarized in this README.

For an isolated local evaluation, run a separate API instance on port `8001`, configure `TWIGGY_API_BASE_URL` and `MCP_SERVER_URL` to point to that same instance, and use a separate evaluation database where possible. The evaluator records measured outcomes; it does not assume that a warning is a successful refusal or count manual-review cases as automatic passes. The script's cost output is an estimated paid-tier equivalent, not an invoice or a claim about the account's billing tier.

## Repository structure

```text
.
├── app/
│   ├── mcp_server/       # Authenticated Streamable HTTP MCP server and tools
│   ├── routers/          # Auth, catalog, cart, orders, chat, group-order routes
│   ├── services/         # Shared commerce, order, memory, and group-order logic
│   ├── guardrails.py     # Deterministic policy checks and ETA helpers
│   ├── models.py         # SQLAlchemy data model
│   ├── seed.py           # Dataset seeder
│   └── simulator.py      # Order lifecycle simulator
├── data/
│   ├── restaurants.json
│   ├── dishes.json
│   └── intents.json      # 40 evaluator scenarios
├── frontend/             # React + Vite application
├── tests/                # Automated backend tests
├── evaluate_intents.py   # End-to-end intent evaluator
├── ARCHITECTURE.md       # System architecture and data flows
├── requirements.txt
└── README.md
```

## Configuration and security notes

- Keep `.env`, API keys, database files, and local virtual environments out of Git.
- MCP requests must include a valid bearer token; tokens are resolved to a single user.
- Individual carts, orders, and chat conversations are scoped to their owner.
- Host Mode uses separate guest access tokens. Guest endpoints omit prices; host-only endpoints expose group totals.
- Order confirmation IDs are user-bound, expire, are single-use, and are invalidated if the cart or relevant checkout details change.
- The high-value threshold defaults to ₹2,000 and can be configured with `HIGH_VALUE_THRESHOLD_INR`.

## Technology stack

**Backend:** Python, FastAPI, SQLAlchemy, Pydantic, SQLite/PostgreSQL, MCP Python SDK, Gemini API.

**Frontend:** React, Vite, JavaScript, CSS.

**Deployment:** Netlify (frontend) and Render (backend).

### Detailed Evaluation Results

The complete case-by-case results for all 40 sample intents,
including individual checks, tool calls, latency, token usage,
and estimated cost, are available here:

[View Complete 40-Intent Evaluation Results](evaluation/evaluation_results_all_40.json)

### How to use live link

The live frontend automatically creates an isolated evaluator session.
No shared demo username or password is required.

For direct REST API or MCP testing, generate a dedicated evaluator bearer token using `POST /api/eval/token`.

For step-by-step instructions, see [MCP Tools and Connection](#mcp-tools-and-connection).
This section explains how to generate an evaluator bearer token, configure MCP Inspector, and connect to Twiggy Genie's remote Streamable HTTP MCP server. The MCP endpoint requires authentication; a token must be supplied in the `Authorization: Bearer <token>` header.
