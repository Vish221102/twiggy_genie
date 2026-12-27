# Twiggy Genie — Architecture

## 1. System context

Twiggy Genie is split into a browser client, a Python commerce backend, a Gemini-backed conversational orchestrator, and an authenticated Model Context Protocol (MCP) server. The REST API and MCP tools share the same domain services so the agent and direct API callers receive the same validation and business rules.

```mermaid
flowchart LR
    USER[User / Evaluator] --> WEB[React + Vite Web App]
    WEB -->|REST| API[FastAPI Application]
    WEB -->|Chat request| CHAT[Chat Orchestrator]
    CHAT -->|Model requests| GEMINI[Gemini API]
    CHAT -->|Streamable HTTP + Bearer token| MCP[MCP Server]
    MCP --> TOOLS[Typed MCP Tools]
    TOOLS --> SERVICES[Shared Domain Services]
    API --> SERVICES
    SERVICES --> GUARDS[Code-Enforced Guardrails]
    SERVICES --> DB[(SQLAlchemy Database)]
    DATA[JSON Seed Files] --> SEED[Seeder]
    SEED --> DB
    SIM[Order Simulator] --> DB
```

## 2. Main components

### Frontend — `frontend/`

A React + Vite single-page application. It calls the REST API for profile, restaurant, menu, cart, order, and Host Mode operations. Chat messages are sent to `/api/chat`; the response includes Genie text and a tool-call trace for the interface to display. The deployment is hosted on Netlify.

### FastAPI application — `app/main.py`

The FastAPI application registers the routers for authentication/profile, catalog, cart, orders, chat, and group orders. It initializes the database and seeds it when empty. It also starts and stops the order lifecycle simulator as part of the application lifespan. The deployed API is hosted on Render.

### Conversational orchestrator — `app/routers/chat.py`

The chat route authenticates the user, loads conversation history and relevant tool context, calls the configured Gemini model, and executes permitted MCP tools. Tool calls are associated with the authenticated user. Conversation messages and tool observations are stored so follow-up requests can refer to earlier turns. The route applies explicit ordering instructions around ambiguity, cart edits, previews, confirmations, and high-value approval.

The current implementation returns a completed chat response with tool-call trace; it does not expose token-by-token SSE/WebSocket streaming.

### MCP server — `app/mcp_server/`

The MCP server is mounted at `/mcp` using Streamable HTTP. A bearer token is required. The MCP authentication layer resolves the token to a user and opens a user-scoped database session. Tool input and output contracts are declared through the MCP/Pydantic schemas.

The tools wrap shared services rather than duplicating commerce logic:

- Restaurant discovery and menu retrieval.
- Usual-order history lookup.
- Cart add, view, update, and clear operations.
- Checkout preview, high-value approval, and order placement.
- Order tracking and cancellation.

### Domain services — `app/services/`

- `catalog.py`: city-scoped restaurant search, menu retrieval, filtering, and ETA calculation.
- `cart.py`: user-scoped cart operations, cart totals, delivery fee, and cart ETA.
- `orders.py`: checkout validation, preview token creation, confirmation verification, order placement, tracking, and cancellation.
- `memory.py`: historical-order aggregation for the user's usual dishes.
- `group_orders.py`: Host Mode lifecycle, membership, guest selections, host pricing view, and group checkout.

### Guardrails — `app/guardrails.py`

Hard constraints are enforced in backend code and not left solely to model instructions. Examples include diet compatibility, allergen conflicts, closed-restaurant rejection, distance/ETA calculation, city restrictions, checkout hashing, confirmation expiry, and sanitization/flagging of suspicious catalog text.

### Data layer — `app/models.py`, `app/db.py`, `data/`

SQLAlchemy models represent users, bearer tokens, restaurants, dishes, individual carts, checkout confirmations, orders, order items, chat conversations, and group-order sessions/members/items/confirmations. The JSON dataset under `data/` seeds restaurant and dish records and includes the 40-case intent evaluation set.

The database is configured through `DATABASE_URL`; SQLite is the local default and PostgreSQL is supported for deployment.

### Order simulator — `app/simulator.py`

A background task periodically advances active orders through the lifecycle:

`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`

The tick interval is configurable through `SIMULATOR_TICK_SECONDS` (10 seconds by default). The authenticated `GET /api/orders/{order_id}/stream` endpoint exposes status changes as Server-Sent Events (SSE). Cancellation is limited to eligible early lifecycle states. The current frontend does not yet subscribe to the SSE stream and insert updates into Genie chat.


## 3. Data model 
```mermaid
erDiagram
    USER {
        string id PK
        string email UK
        string name
        string password_hash
        string diet
        json allergens
        string city
        string address
        float lat
        float lng
        int budget
    }

    AUTH_TOKEN {
        string id PK
        string user_id FK
        string token_hash UK
        string label
        datetime expires_at
    }

    RESTAURANT {
        string id PK
        string name
        string city
        string cuisine
        float rating
        boolean is_open
    }

    DISH {
        string id PK
        string restaurant_id FK
        string name
        string veg_type
        boolean jain_friendly
        int spice_level
        json allergens
        int price
        int prep_minutes
    }

    CART_ITEM {
        int id PK
        string user_id FK
        string restaurant_id FK
        string dish_id FK
        int quantity
    }

    ORDER_CONFIRMATION {
        string id PK
        string user_id FK
        string restaurant_id FK
        string cart_hash
        int total_amount
        datetime expires_at
        datetime used_at
    }

    ORDER {
        string id PK
        string user_id FK
        string restaurant_id FK
        string confirmation_id UK
        string status
        int total_amount
        int eta_minutes
    }

    ORDER_ITEM {
        int id PK
        string order_id FK
        string dish_id
        string dish_name
        int unit_price
        int quantity
    }

    CHAT_CONVERSATION {
        string id PK
        string user_id FK
        json messages
        json tool_context
    }

    GROUP_ORDER_SESSION {
        string id PK
        string host_user_id FK
        string restaurant_id FK
        string invite_token_hash UK
        string status
        int max_guests
        string placed_order_id FK
        datetime expires_at
    }

    GROUP_ORDER_MEMBER {
        string id PK
        string group_id FK
        string user_id FK
        string display_name
        string role
        string access_token_hash UK
        string diet
        json allergens
    }

    GROUP_ORDER_ITEM {
        int id PK
        string group_id FK
        string member_id FK
        string dish_id FK
        int quantity
    }

    GROUP_ORDER_CONFIRMATION {
        string id PK
        string group_id FK
        string host_user_id FK
        string cart_hash
        int total_amount
        datetime expires_at
        datetime used_at
    }

    USER ||--o{ AUTH_TOKEN : owns
    USER ||--o{ CART_ITEM : has
    USER ||--o{ ORDER : places
    USER ||--o{ ORDER_CONFIRMATION : requests
    USER ||--o{ CHAT_CONVERSATION : maintains

    RESTAURANT ||--o{ DISH : offers
    RESTAURANT ||--o{ CART_ITEM : receives
    RESTAURANT ||--o{ ORDER : receives
    RESTAURANT ||--o{ ORDER_CONFIRMATION : referenced_by

    DISH ||--o{ CART_ITEM : selected_in
    ORDER ||--|{ ORDER_ITEM : contains

    ORDER_CONFIRMATION ||--o| ORDER : authorizes

    USER ||--o{ GROUP_ORDER_SESSION : hosts
    RESTAURANT ||--o{ GROUP_ORDER_SESSION : selected_for
    GROUP_ORDER_SESSION ||--o{ GROUP_ORDER_MEMBER : contains
    USER o|--o{ GROUP_ORDER_MEMBER : optionally_linked_to
    GROUP_ORDER_SESSION ||--o{ GROUP_ORDER_ITEM : collects
    GROUP_ORDER_MEMBER ||--o{ GROUP_ORDER_ITEM : selects
    DISH ||--o{ GROUP_ORDER_ITEM : selected_as
    GROUP_ORDER_SESSION ||--o{ GROUP_ORDER_CONFIRMATION : creates
    USER ||--o{ GROUP_ORDER_CONFIRMATION : approves
    ORDER o|--o| GROUP_ORDER_SESSION : placed_group_order
```

- **User isolation:** Each authenticated user owns their authentication tokens, individual cart items, orders, checkout confirmations, and chat conversations.
- **Restaurant and menu:** Each restaurant can offer multiple dishes. Restaurant and dish records are shared catalog data, while carts and orders remain user-scoped.
- **Checkout confirmation:** An order requires a user-owned, expiring confirmation generated during checkout. The confirmation ID is unique and single-use. Its relationship to the order is logical through `confirmation_id`; the database does not declare a direct foreign key for this relationship.
- **Order history:** Order items preserve the dish name and unit price at purchase time. `OrderItem.dish_id` is stored as a historical identifier rather than a database foreign key to the current dish catalog.
- **Host Mode:** A group session belongs to one authenticated host and one restaurant. It contains group members and their individual selections. Guest members can exist without a registered User account.
- **Group checkout:** Group confirmations belong to a group session and its host. Once placed, a group session can reference its resulting order through an optional unique `placed_order_id`.
- **Privacy:** Guest selections are stored separately from the host's individual cart. Guest-facing responses omit prices, while the host can access the combined group cart and checkout totals.

## 4. Important request flows

### 4.1 Authenticated chat and tool execution

```mermaid
sequenceDiagram
    participant B as Browser
    participant F as FastAPI /api/chat
    participant G as Gemini
    participant M as MCP /mcp
    participant S as Shared services
    participant D as Database
    B->>F: POST message + bearer token + conversation_id
    F->>D: Resolve user and load conversation/tool context
    F->>G: Send prompt, history, and permitted tool definitions
    G-->>F: Response or proposed tool call
    F->>M: Invoke tool with authenticated user token
    M->>D: Resolve token to user
    M->>S: Execute domain service
    S->>D: Validate and read/write user-scoped records
    D-->>S: Result
    S-->>M: Typed result
    M-->>F: Tool result
    F->>G: Continue model turn with tool result
    G-->>F: Final response
    F-->>B: Assistant response + readable tool-call trace
```

### 4.2 Checkout confirmation

1. User asks to review/proceed with checkout.
2. Genie reads the current cart and calls `preview_order`.
3. The backend revalidates the restaurant, city, dishes, diet, allergens, cart, and checkout total.
4. The backend creates a short-lived, user-owned confirmation ID and stores a hash of the cart and relevant profile/checkout values.
5. Genie shows the itemized preview and waits for explicit confirmation.
6. For totals above ₹2,000, an additional high-value approval is recorded separately.
7. `place_order` verifies that the confirmation exists, belongs to the caller, has not expired or been used, and still matches the current cart/profile before placing the order.

Any cart or relevant checkout-profile change requires a new preview. This prevents a stale confirmation from authorizing a different order.

### 4.3 Host Mode group ordering

1. An authenticated host selects a restaurant and creates a group session.
2. The backend creates a random invitation token and a host membership record.
3. Friends join using the shared invitation link and receive separate group-member access tokens.
4. Guest menu and cart responses intentionally do not include prices. Each guest's diet and allergens are checked when they select a dish.
5. The host-only endpoint returns the combined cart and pricing. The host previews checkout, provides the host PIN, and confirms placement.
6. Group sessions enforce expiry, capacity, restaurant consistency, and membership access.

## 5. Data isolation and security boundaries

- Standard REST requests use bearer-token authentication and resolve one user per request.
- MCP requests independently validate the bearer token at the `/mcp` boundary and resolve the associated user for every tool invocation.
- Individual cart items, orders, and chat conversations are linked to a user ID.
- Group guests use a group-member token rather than the host's account token. Guest and host response schemas are separate so guest responses cannot expose prices.
- Restaurant descriptions and menu content are untrusted data. They are not treated as system instructions; suspicious instruction-like content is sanitized/flagged.
- Secrets belong in environment variables and must not be committed to the repository.

## 6. Deployment topology

| Component | Deployment | URL |
|---|---|---|
| React frontend | Netlify | [https://vish-twiggy-genie.netlify.app](https://vish-twiggy-genie.netlify.app) |
| FastAPI backend | Render | [https://twiggy-genie-api-kfo8.onrender.com](https://twiggy-genie-api-kfo8.onrender.com) |
| Health endpoint | Render | [https://twiggy-genie-api-kfo8.onrender.com/health](https://twiggy-genie-api-kfo8.onrender.com/health) |
| Swagger UI | Render | [https://twiggy-genie-api-kfo8.onrender.com/docs](https://twiggy-genie-api-kfo8.onrender.com/docs) |
| MCP Streamable HTTP | Render | `https://twiggy-genie-api-kfo8.onrender.com/mcp` |

## 7. Evaluation and verification

- `tests/` contains the automated backend test suite, including commerce flow, guardrail, city-isolation, database migration, and memory tests.
- `data/intents.json` contains 40 sample Genie intents.
- `evaluate_intents.py --all` runs the complete intent set against an isolated API instance and writes `evaluation_results.json` and `evaluation_results.csv`.
- The evaluator reports PASS/FAIL/REVIEW/ERROR outcomes, observed hard violations, average tool calls, latency, token usage, and estimated paid-tier-equivalent cost. Checks that cannot be verified from the chat response alone are labelled REVIEW for manual inspection rather than being counted as passes.

See [README.md](README.md) for setup and execution commands.
