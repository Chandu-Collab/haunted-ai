from tests.conftest import signup


async def test_memories_are_private_and_ranked_by_relevance(client):
    user = await signup(client)
    other = await signup(client, "other@example.com")
    h = user["headers"]
    for text in [
        "I adore the sea and old lighthouses",
        "My sister lives in Paris",
        "I am afraid of spiders",
    ]:
        res = await client.post("/api/ai-memory/memory", json={"content": text}, headers=h)
        assert res.status_code == 201

    found = (
        await client.get(
            f"/api/ai-memory/memory/{user['id']}?query=lighthouses by the sea&limit=1", headers=h
        )
    ).json()
    assert found["memories"][0]["content"] == "I adore the sea and old lighthouses"
    assert found["memories"][0]["accessCount"] == 1

    snooping = await client.get(f"/api/ai-memory/memory/{user['id']}", headers=other["headers"])
    assert snooping.status_code == 403
    assert (await client.get(f"/api/ai-memory/memory/{user['id']}")).status_code == 401


async def test_memory_search_works_without_embeddings(client, fake_ai):
    user = await signup(client)
    fake_ai.fail = True
    for text in ["I love jazz music", "My cat is called Pumpkin"]:
        await client.post("/api/ai-memory/memory", json={"content": text}, headers=user["headers"])
    found = (
        await client.get(
            f"/api/ai-memory/memory/{user['id']}?query=what is my cat called&limit=1",
            headers=user["headers"],
        )
    ).json()
    assert found["memories"][0]["content"] == "My cat is called Pumpkin"


async def test_relationship_and_sentiment(client):
    user = await signup(client)
    h = user["headers"]
    fresh = (await client.get(f"/api/ai-memory/relationship/{user['id']}/luna", headers=h)).json()
    assert fresh["relationship"]["isNew"] is True

    for _ in range(7):
        res = await client.post(
            "/api/ai-memory/relationship/update",
            json={
                "userId": user["id"],
                "ghostPersonalityId": "luna",
                "interactionData": {"sentiment": 0.8, "duration": 30, "trustChange": 0.5},
            },
            headers=h,
        )
    rel = res.json()["relationship"]
    assert rel["conversationCount"] == 7 and rel["status"] == "acquaintance"

    analysis = await client.post(
        "/api/ai-memory/sentiment/analyze",
        json={"messageId": "m1", "content": "What a lovely evening"},
        headers=h,
    )
    assert analysis.json()["analysis"]["emotions"]["joy"] == 0.7
    trend = (await client.get(f"/api/ai-memory/sentiment/trend/{user['id']}", headers=h)).json()
    assert trend["sentimentTrend"]["recentCount"] == 1

    context = await client.post(
        "/api/ai-memory/context",
        json={"ghostPersonalityId": "luna", "currentMessage": "hello"},
        headers=h,
    )
    assert context.json()["context"]["relationship"]["status"] == "acquaintance"


async def test_health(client):
    assert (await client.get("/health")).json() == {"status": "ok", "database": "connected"}
