import hashlib
import os
from collections.abc import AsyncIterator, Sequence

import httpx
import pytest
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

os.environ.setdefault("JWT_SECRET", "test-secret-test-secret-test-secret-12")

from app.core.config import Settings  # noqa: E402
from app.db.session import build_engine, make_sessionmaker  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import Base  # noqa: E402
from app.services.ai import AIError, GenerationOptions, Turn  # noqa: E402
from app.services.ai_memory import SentimentResult  # noqa: E402
from app.services.games import Riddle, Trivia  # noqa: E402
from app.services.images import ImageAnalysis  # noqa: E402
from app.services.stories import Scene, SceneChoice  # noqa: E402

TEST_SECRET = "node-compat-secret-node-compat-secret-1"


class FakeAI:
    """Deterministic stand-in for Gemini. Records every call; `fail = True` simulates outages."""

    def __init__(self) -> None:
        self.fail = False
        self.calls: list[dict] = []

    def _record(self, kind: str, turns: Sequence[Turn], system: str | None) -> None:
        if self.fail:
            raise AIError("simulated outage")
        self.calls.append({"kind": kind, "turns": list(turns), "system": system or ""})

    @property
    def last(self) -> dict:
        return self.calls[-1]

    async def generate(self, turns, *, system=None, options=GenerationOptions()) -> str:
        self._record("generate", turns, system)
        return f"Boo! You said: {turns[-1].text}"

    async def stream(self, turns, *, system=None, options=GenerationOptions()):
        self._record("stream", turns, system)
        for piece in ["Wooo", "ooo, ", "hello mortal"]:
            yield piece

    async def generate_json(self, turns, schema, *, system=None, options=GenerationOptions()):
        self._record("json", turns, system)
        if schema is Scene:
            n = len(self.calls)
            return Scene(
                title="The Whispering Stair",
                text=f"Scene {n}: the candle gutters as you move.",
                atmosphere="cold and close",
                emotionalIntensity="medium",
                choices=[
                    SceneChoice(text="Open the door", consequenceMood="brave"),
                    SceneChoice(text="Continue down the hall", consequenceMood="curious"),
                    SceneChoice(text="Hide", consequenceMood="fearful"),
                ],
            )
        if schema is Trivia:
            return Trivia(question="Q?", options=["a", "b", "c", "d"], answer="b", hint="hint")
        if schema is Riddle:
            return Riddle(question="What am I?", answer="  GHOST ")
        if schema is SentimentResult:
            return SentimentResult(
                overallSentiment=0.6,
                joy=0.7,
                sadness=0.1,
                anger=0.0,
                fear=0.1,
                surprise=0.2,
                disgust=0.0,
                stressLevel=0.2,
                engagementLevel=0.8,
                topics=["music"],
                conversationalTone="casual",
                emotionalState="content",
            )
        if schema is ImageAnalysis:
            return ImageAnalysis(description="A foggy graveyard", mood="eerie")
        raise AssertionError(f"unexpected schema {schema}")

    async def embed(self, text: str) -> list[float]:
        if self.fail:
            raise AIError("simulated outage")
        vector = [0.0] * 64
        for word in text.lower().split():
            vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % 64] += 1.0  # noqa: S324
        return vector


@pytest.fixture
def fake_ai() -> FakeAI:
    return FakeAI()


@pytest.fixture
async def app(fake_ai, tmp_path):
    # Fast in-memory SQLite by default; set TEST_DATABASE_URL to run against real Postgres.
    postgres_url = os.environ.get("TEST_DATABASE_URL")
    if postgres_url:
        engine = build_engine(
            Settings(jwt_secret=TEST_SECRET, database_url=postgres_url).database_url
        )
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
    else:
        engine = create_async_engine(
            "sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    settings = Settings(
        jwt_secret=TEST_SECRET,
        database_url="sqlite+aiosqlite://",
        upload_dir=str(tmp_path / "uploads"),
        rate_limit_chat_per_minute=1000,
        rate_limit_auth_per_minute=1000,
        rate_limit_ai_per_minute=1000,
    )
    application = create_app(settings, ai=fake_ai, sessionmaker=make_sessionmaker(engine))
    yield application
    await engine.dispose()


@pytest.fixture
async def client(app) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def signup(client: httpx.AsyncClient, email: str = "ghost@example.com") -> dict:
    res = await client.post("/api/auth/signup", json={"email": email, "password": "s3cret-pass"})
    assert res.status_code == 201, res.text
    data = res.json()
    return {"id": data["user"]["id"], "headers": {"Authorization": f"Bearer {data['token']}"}}
