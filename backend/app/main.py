import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.routes import ai_memory, auth, chat, games, ghosts, progress, rooms, stories
from app.core.config import Settings, get_settings
from app.core.rate_limit import RateLimiter
from app.db.session import build_engine, make_sessionmaker
from app.services.ai import AIProvider, build_provider
from app.services.ai_memory import AIMemoryService
from app.services.chat import ChatService
from app.services.games import GamesService
from app.services.weather import WeatherService

logger = logging.getLogger("haunted_ai")


def create_app(
    settings: Settings | None = None,
    *,
    ai: AIProvider | None = None,
    sessionmaker: async_sessionmaker[AsyncSession] | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = None
        if sessionmaker is None:
            engine = build_engine(settings.database_url)
            app.state.sessionmaker = make_sessionmaker(engine)
        yield
        if engine is not None:
            await engine.dispose()

    app = FastAPI(
        title="Haunted AI API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None,
    )

    provider = ai or build_provider(settings)
    weather_service = WeatherService(settings.weather_api_key)
    app.state.settings = settings
    app.state.ai = provider
    app.state.weather_service = weather_service
    app.state.chat_service = ChatService(
        provider, weather_service, history_turns=settings.chat_history_turns
    )
    app.state.games_service = GamesService(provider)
    app.state.memory_service = AIMemoryService(provider)
    app.state.limiters = {
        "chat": RateLimiter(settings.rate_limit_chat_per_minute),
        "auth": RateLimiter(settings.rate_limit_auth_per_minute),
        "ai": RateLimiter(settings.rate_limit_ai_per_minute),
    }
    if sessionmaker is not None:
        app.state.sessionmaker = sessionmaker

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Content-Type",
            "Authorization",
            "Accept",
            "Cache-Control",
            "Pragma",
            "Expires",
            "X-Requested-With",
        ],
    )

    # The frontend reads errors as {"error": "..."}.
    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(
            {"error": exc.detail},
            status_code=exc.status_code,
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"]}
            for e in exc.errors()
        ]
        return JSONResponse({"error": "Invalid request", "details": details}, status_code=422)

    @app.exception_handler(Exception)
    async def unexpected_error(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error", exc_info=exc)
        return JSONResponse({"error": "Something went wrong"}, status_code=500)

    @app.get("/health", tags=["health"])
    async def health(request: Request) -> dict:
        try:
            async with request.app.state.sessionmaker() as db:
                await db.execute(text("SELECT 1"))
            database = "connected"
        except Exception:  # noqa: BLE001 - health must report, not raise
            database = "disconnected"
        return {"status": "ok", "database": database}

    @app.get("/", include_in_schema=False)
    async def root() -> dict:
        return {"name": "Haunted AI API", "docs": "/docs"}

    auth_limit = app.state.limiters["auth"]

    @app.middleware("http")
    async def limit_auth(request: Request, call_next):
        if request.url.path in ("/api/auth/login", "/api/auth/signup"):
            client = request.client.host if request.client else "unknown"
            try:
                auth_limit.check(client)
            except HTTPException as exc:
                return JSONResponse({"error": exc.detail}, status_code=exc.status_code)
        return await call_next(request)

    for module in (auth, chat, stories, games, ghosts, rooms, progress, ai_memory):
        app.include_router(module.router)

    uploads = Path(settings.upload_dir)
    uploads.mkdir(parents=True, exist_ok=True)
    app.mount("/uploads", StaticFiles(directory=uploads), name="uploads")
    return app
