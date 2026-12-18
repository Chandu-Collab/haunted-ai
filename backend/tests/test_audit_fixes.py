"""Regression tests for fixes from the Haunted AI code audit."""

import time

from sqlalchemy import select

from app.core.rate_limit import RateLimiter
from app.models import Memory, Relationship, SentimentRecord
from tests.conftest import signup


async def test_custom_ghost_personality_is_used_in_chat(client, fake_ai):
    user = await signup(client, "creator@example.com")
    created = await client.post(
        "/api/ghosts",
        json={
            "name": "Captain Vex",
            "backstory": "A cursed pirate captain who speaks in nautical riddles.",
            "personalityTraits": ["boisterous", "salty"],
            "activityLevel": "active",
        },
        headers=user["headers"],
    )
    assert created.status_code == 201
    ghost_id = created.json()["id"]

    res = await client.post(
        "/api/chat/send",
        json={
            "content": "Ahoy there!",
            "sessionId": "custom-ghost-session",
            "personalityId": ghost_id,
        },
        headers=user["headers"],
    )
    assert res.status_code == 200
    assert res.json()["analysis"]["personality"] == ghost_id
    # Confirm the custom ghost's name & backstory reached the AI system prompt (B3).
    assert any("Captain Vex" in call["system"] for call in fake_ai.calls)
    assert any("nautical riddles" in call["system"] for call in fake_ai.calls)


async def test_server_records_sentiment_memory_and_relationship(client, app):
    user = await signup(client, "memory@example.com")
    # High-importance emotional personal message should be saved as a long-term memory (B20).
    res = await client.post(
        "/api/chat/send",
        json={
            "content": (
                "I am so excited and I love my new painting because I worked on it all night!"
            ),
            "sessionId": "mem-session-1",
            "personalityId": "casper",
        },
        headers=user["headers"],
    )
    assert res.status_code == 200

    # Ordinary short message should NOT create a long-term memory (B20).
    res2 = await client.post(
        "/api/chat/send",
        json={
            "content": "What time is it right now?",
            "sessionId": "mem-session-1",
            "personalityId": "casper",
        },
        headers=user["headers"],
    )
    assert res2.status_code == 200

    async with app.state.sessionmaker() as db:
        sentiments = (
            await db.scalars(
                select(SentimentRecord).where(SentimentRecord.user_id == user["id"])
            )
        ).all()
        assert len(sentiments) == 2

        memories = (
            await db.scalars(select(Memory).where(Memory.user_id == user["id"]))
        ).all()
        assert len(memories) == 1

        rel = await db.scalar(select(Relationship).where(Relationship.user_id == user["id"]))
        assert rel is not None and rel.conversation_count == 2


async def test_session_history_and_export_enforce_owner_and_json_format(client):
    owner = await signup(client, "session-owner@example.com")
    other = await signup(client, "session-other@example.com")

    send = await client.post(
        "/api/chat/send",
        json={"content": "Private secret message", "sessionId": "priv-sess-1"},
        headers=owner["headers"],
    )
    assert send.status_code == 200

    # Other user and guests cannot read, export, or send into owner's session (B12, B18)
    assert (
        await client.get("/api/chat/history/priv-sess-1", headers=other["headers"])
    ).status_code == 403
    assert (await client.get("/api/chat/history/priv-sess-1")).status_code == 403
    assert (
        await client.post(
            "/api/chat/send",
            json={"content": "intrude", "sessionId": "priv-sess-1"},
            headers=other["headers"],
        )
    ).status_code == 403
    assert (
        await client.post(
            "/api/chat/send",
            json={"content": "intrude", "sessionId": "priv-sess-1"},
        )
    ).status_code == 403

    # Owner can export as JSON (B15)
    export_json = await client.get(
        "/api/chat/export?sessionId=priv-sess-1&format=json", headers=owner["headers"]
    )
    assert export_json.status_code == 200
    assert export_json.headers["content-type"].startswith("application/json")
    data = export_json.json()
    assert isinstance(data, list) and len(data) == 2


async def test_story_options_endpoint(client):
    res = await client.get("/api/chat/story-options")
    assert res.status_code == 200
    body = res.json()
    assert "horror" in body["genres"]
    assert "mysterious" in body["moods"]
    assert body["partsByLength"]["long"] >= body["partsByLength"]["short"]


def test_rate_limiter_sweeps_stale_entries():
    limiter = RateLimiter(per_minute=5, sweep_interval=0.0)
    limiter.check("old-ip")
    limiter._hits["old-ip"][0] = time.monotonic() - 120
    limiter.check("new-ip")
    assert "old-ip" not in limiter._hits
    assert "new-ip" in limiter._hits
