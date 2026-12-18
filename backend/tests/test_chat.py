import base64
import json

from app.services.content import get_personality


async def send(client, content, session="sess-1", **extra):
    body = {"content": content, "sessionId": session, "personalityId": "luna", **extra}
    res = await client.post("/api/chat/send", json=body)
    assert res.status_code == 200, res.text
    return res.json()


async def test_send_returns_reply_and_saves_both_messages(client, fake_ai):
    data = await send(client, "Hello ghost")
    assert data["reply"] == "Boo! You said: Hello ghost"
    assert [m["isGhost"] for m in data["messages"]] == [False, True]
    assert data["messages"][1]["content"] == data["reply"]
    assert data["analysis"]["personality"] == "luna"
    # The personality's own prompt drives the reply, and the AI disclosure is always there.
    assert get_personality("luna")["systemPrompt"][:40] in fake_ai.last["system"]
    assert "AI character" in fake_ai.last["system"]

    history = (await client.get("/api/chat/history/sess-1")).json()
    assert [m["content"] for m in history] == ["Hello ghost", data["reply"]]


async def test_history_is_sent_as_real_turns(client, fake_ai):
    await send(client, "First message")
    await send(client, "Second message")
    turns = fake_ai.last["turns"]
    assert [t.role for t in turns] == ["user", "model", "user"]
    assert turns[0].text == "First message"
    assert turns[-1].text == "Second message"


async def test_memory_persists_between_messages(client, fake_ai):
    await send(client, "Hi, my name is Morgan and I love old lighthouses")
    await send(client, "What do you remember?")
    system = fake_ai.last["system"]
    assert "Morgan" in system
    assert "lighthouses" in system
    assert "spoken with them 1 times" in system


async def test_falls_back_to_character_line_when_ai_fails(client, fake_ai):
    fake_ai.fail = True
    data = await send(client, "Hello?")
    assert data["reply"] in get_personality("luna")["fallbackLines"]


async def test_self_harm_message_triggers_care_mode(client, fake_ai):
    data = await send(client, "I want to die, nothing matters")
    assert data["analysis"]["safety"] == {"flag": "self_harm"}
    assert "988" in fake_ai.last["system"]


async def test_image_is_sent_to_the_model(client, fake_ai):
    image = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\nfake").decode()
    data = await send(client, "Look at this", imageBase64=image)
    assert fake_ai.last["turns"][-1].images[0].mime_type == "image/png"
    assert data["messages"][0]["imageAnalysis"] == {"attached": True, "mimeType": "image/png"}

    bad = await client.post(
        "/api/chat/send",
        json={"content": "x", "sessionId": "s2", "imageBase64": "not base64!!"},
    )
    assert bad.status_code == 400


async def test_stream_sends_tokens_then_saved_message(client):
    async with client.stream(
        "POST",
        "/api/chat/send/stream",
        json={"content": "Hi", "sessionId": "stream-1", "personalityId": "pip"},
    ) as res:
        assert res.headers["content-type"].startswith("text/event-stream")
        body = "".join([chunk async for chunk in res.aiter_text()])
    events = [block for block in body.strip().split("\n\n") if block]
    tokens = [json.loads(e.split("data: ", 1)[1])["text"] for e in events if "event: token" in e]
    assert "".join(tokens) == "Woooooo, hello mortal"
    done = json.loads(events[-1].split("data: ", 1)[1])
    assert done["message"]["content"] == "Woooooo, hello mortal"
    history = (await client.get("/api/chat/history/stream-1")).json()
    assert [m["isGhost"] for m in history] == [False, True]


async def test_search_and_export_must_be_scoped(client):
    await send(client, "The lighthouse keeper", session="a")
    await send(client, "Unrelated", session="b")
    assert (await client.get("/api/chat/search?q=lighthouse")).status_code == 400

    found = (await client.get("/api/chat/search?q=lighthouse&sessionId=a")).json()
    assert {m["sessionId"] for m in found} == {"a"}
    assert any("lighthouse" in m["content"] for m in found)

    percent = (await client.get("/api/chat/search?q=%25&sessionId=a")).json()
    assert percent == []  # "%" is matched literally, not as a wildcard

    export = await client.get("/api/chat/export?sessionId=a")
    assert "attachment" in export.headers["content-disposition"]
    assert "You: The lighthouse keeper" in export.text
    assert "Unrelated" not in export.text


async def test_personalities_hide_system_prompts(client):
    people = (await client.get("/api/chat/personalities")).json()
    assert {p["id"] for p in people} >= {"casper", "luna", "pip"}
    assert all("systemPrompt" not in p for p in people)


async def test_validation(client):
    too_long = await client.post("/api/chat/send", json={"content": "x" * 5000, "sessionId": "s"})
    assert too_long.status_code == 422
    bad_session = await client.post("/api/chat/send", json={"content": "hi", "sessionId": "a b"})
    assert bad_session.status_code == 422


async def test_rate_limit(client, app):
    app.state.limiters["chat"].per_minute = 2
    await send(client, "one")
    await send(client, "two")
    res = await client.post("/api/chat/send", json={"content": "three", "sessionId": "sess-1"})
    assert res.status_code == 429
    assert "slow down" in res.json()["error"]


async def test_weather_and_atmosphere(client):
    weather = (await client.get("/api/chat/weather?lat=51.5&lon=-0.12")).json()
    assert 0 <= weather["weather"]["spiritualIntensity"] <= 100
    atmosphere = await client.post(
        "/api/chat/spiritual-atmosphere", json={"lat": 51.5, "lon": -0.12}
    )
    assert atmosphere.json()["success"] is True
    bad = await client.post("/api/chat/spiritual-atmosphere", json={"lat": 999, "lon": 0})
    assert bad.status_code == 422


async def test_greeting_and_image_analysis(client, fake_ai):
    assert (await client.get("/api/chat/greeting")).json()["greeting"].startswith("Boo!")
    image = base64.b64encode(b"\xff\xd8\xffjpeg").decode()
    res = await client.post("/api/chat/analyze-image", json={"imageBase64": image})
    assert res.json()["analysis"]["description"] == "A foggy graveyard"
    fake_ai.fail = True
    res = await client.post("/api/chat/analyze-image", json={"imageBase64": image})
    assert res.json()["analysis"]["mood"] == "enigmatic"


def test_keyword_mood_counts_emotion_words_toward_polarity():
    from app.services.sentiment import analyze_mood

    assert analyze_mood("I am so happy today")["overallSentiment"] > 0
    assert analyze_mood("I feel sad and lonely")["overallSentiment"] < 0
    assert analyze_mood("The hallway is long")["overallSentiment"] == 0
