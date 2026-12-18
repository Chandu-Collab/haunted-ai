# Haunted AI — FastAPI backend

A Python backend for the existing React client in `../client`. It serves the same
endpoints the client calls today, so it can replace the Node server in `../server`
by changing one variable: `VITE_API_BASE_URL`.

The Node server is left as it is. The two can run side by side.

## Stack

- FastAPI, SQLAlchemy 2 (async), Alembic
- Postgres in production (asyncpg); SQLite for local work and tests
- Google Gemini through the `google-genai` SDK (optional: every AI feature has a fallback)

## Setup

Requires Python 3.12 or newer.

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env        # then set JWT_SECRET (32+ characters)
alembic upgrade head        # create the tables
uvicorn app.asgi:app --reload --port 8000
```

Then point the client at it, in `client/.env`:

```
VITE_API_BASE_URL=http://localhost:8000
```

Interactive API docs are at http://localhost:8000/docs (turned off when `ENVIRONMENT=production`).
`GET /health` checks the database connection.

## Configuration

All settings are environment variables; see [.env.example](.env.example).

| Variable | Required | Notes |
|---|---|---|
| `JWT_SECRET` | yes | 32+ characters. Same value as Node's to share login tokens. |
| `DATABASE_URL` | production | `postgres://…` URLs are converted automatically. `sslmode=require` is supported. |
| `GEMINI_API_KEY` | no | Without it, chat, stories and games use built-in fallback content. |
| `WEATHER_API_KEY` | no | OpenWeather. Without it, weather is simulated. |
| `CORS_ORIGINS` | no | Comma-separated. Defaults to the Netlify site and localhost. |

## Project layout

```
app/
  main.py            app factory: middleware, error format, routers
  asgi.py            `app` for uvicorn
  core/              settings, password hashing and JWT, rate limiting
  db/                engine, session, base model
  models/            SQLAlchemy tables
  schemas.py         request and response models (camelCase JSON)
  api/
    deps.py          shared dependencies (db, current user, services)
    routes/          auth, chat, stories, games, ghosts, rooms, progress, ai_memory
  services/
    ai/              provider interface, Gemini implementation, offline fallback
    chat.py          prompt building, history, generate and stream
    stories.py       built-in and AI-written interactive stories
    games.py         trivia, riddles, fortunes, spells, translation
    ai_memory.py     long-term memories, sentiment, relationships
    ...              weather, sentiment, safety, session memory, images
  content/           personalities.json and stories.json (exported from the Node source)
alembic/             migrations
tests/               pytest suite
```

## Conventions

- **JSON** is camelCase both ways; Python code is snake_case.
- **Errors** always look like `{"error": "message"}`, which is what the client reads.
  Validation errors are `422` with `{"error": "Invalid request", "details": [...]}`.
- **Auth** is `Authorization: Bearer <token>`. Anything that writes data or reads a
  user's private data needs a token, and a `userId` in a body or path must match it.
  Chat and story play also work anonymously.
- **AI calls** go through the `AIProvider` interface. If the call fails or times out,
  the user gets an in-character fallback, not an error.

## Compatibility with the Node server

- Passwords use the same scrypt format, so accounts created by Node can log in here.
- Tokens are the same HS256 JWTs with a `userId` claim.
- Tables have their own names (`users`, `chat_messages`, `rooms`, …), so they do not
  collide with Node's tables if both point at the same database. Existing Node data
  is not copied over; that needs a one-off import script.

## Endpoints

| Area | Routes |
|---|---|
| Auth | `POST /api/auth/signup`, `POST /api/auth/login`, `GET /api/auth/me`, nickname, avatar, rituals |
| Chat | `POST /api/chat/send`, `POST /api/chat/send/stream` (SSE), history, search, export, personalities, greeting, weather, spiritual-atmosphere, analyze-image |
| Stories | `/api/chat/stories`, `/api/chat/story/start`, `/choice`, `/generate`, `/continue` |
| Games | `/api/games/*`, `POST /api/translate-message` |
| Ghosts | `/api/ghosts` CRUD, stats, clone, appearance |
| Rooms | `/api/rooms` list, create, join, join by invite, leave, decorate, wallpaper upload |
| Progress | `/api/interactions/{sessionId}` |
| AI memory | `/api/ai-memory/memory`, sentiment analyze and trend, relationship, context |

The full list with request and response shapes is at `/docs`.

## Tests

```bash
pytest                 # in-memory SQLite, fake AI provider; no network needed
ruff check app tests
```

To run the same suite against Postgres:

```bash
TEST_DATABASE_URL=postgresql://user:pass@localhost:5432/haunted_test pytest
```

The test database's tables are dropped and recreated, so use a throwaway database.

## Migrations

```bash
alembic upgrade head                                  # apply
alembic revision --autogenerate -m "describe change"  # after editing app/models
alembic check                                         # fails if models and migrations differ
```

## Deploying (for example on Render)

- Build: `pip install .`
- Pre-deploy: `alembic upgrade head`
- Start: `uvicorn app.asgi:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips='*'`
  (`--proxy-headers` is required behind Render/reverse proxies so rate limiting uses the real client IP instead of the proxy IP.)
- Set `ENVIRONMENT=production`, `DATABASE_URL`, `JWT_SECRET`, `GEMINI_API_KEY` and `CORS_ORIGINS`.

Uploaded room wallpapers are saved to `UPLOAD_DIR` on local disk. On hosts with an
ephemeral disk (Render's free tier, for example) they are lost on redeploy; use a
persistent disk or move uploads to object storage before relying on them.
Rate limits are kept in memory per process, so they are per instance.
