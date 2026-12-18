async def test_lists_built_in_stories(client):
    stories = (await client.get("/api/chat/stories")).json()
    assert {s["id"] for s in stories} == {"mansion_mystery", "lonely_spirit"}


async def test_unknown_story_is_404(client):
    res = await client.post("/api/chat/story/start", json={"sessionId": "s", "storyId": "nope"})
    assert res.status_code == 404


async def test_scripted_choice_then_ai_written_scene(client, fake_ai):
    start = await client.post(
        "/api/chat/story/start",
        json={"sessionId": "s", "storyId": "mansion_mystery", "userName": "Rae"},
    )
    segment = start.json()["segment"]
    assert 'calling "Rae"' in segment["text"]

    # "enter_cautiously" has a scripted next scene...
    scripted = await client.post(
        "/api/chat/story/choice", json={"sessionId": "s", "choiceId": "enter_cautiously"}
    )
    assert scripted.json()["segment"]["id"] == "careful_entry"
    assert fake_ai.calls == []

    # ...but "follow_footprints" had none: Node ended the story here; now the AI writes it.
    written = await client.post(
        "/api/chat/story/choice", json={"sessionId": "s", "choiceId": "follow_footprints"}
    )
    data = written.json()
    assert data["isStoryActive"] is True
    assert data["segment"]["text"].startswith("Scene")
    assert "Follow the mysterious footprints" in fake_ai.last["turns"][0].text
    # Choice text must not contain "continue": the frontend routes those to /story/continue.
    assert all("continu" not in c["text"].lower() for c in data["segment"]["choices"])


async def test_story_progress_survives_a_restart(client, app, fake_ai):
    await client.post("/api/chat/story/start", json={"sessionId": "s", "storyId": "lonely_spirit"})
    app.state.ai = fake_ai  # a "restart" would only lose in-memory state; ours is in the DB
    res = await client.post(
        "/api/chat/story/choice", json={"sessionId": "s", "choiceId": "ask_about_book"}
    )
    assert res.json()["isStoryActive"] is True


async def test_built_in_story_ends_after_max_scenes(client):
    await client.post("/api/chat/story/start", json={"sessionId": "s", "storyId": "lonely_spirit"})
    choice_id, active, scenes = "approach_kindly", True, 0
    while active and scenes < 20:
        data = (
            await client.post(
                "/api/chat/story/choice", json={"sessionId": "s", "choiceId": choice_id}
            )
        ).json()
        active = data["isStoryActive"]
        scenes += 1
        if active:
            choice_id = data["segment"]["choices"][0]["id"]
    assert not active
    assert data["segment"]["choices"] == []
    after = await client.post(
        "/api/chat/story/choice", json={"sessionId": "s", "choiceId": choice_id}
    )
    assert after.json()["isStoryActive"] is False


async def test_custom_multi_part_story_to_the_end(client):
    res = await client.post(
        "/api/chat/story/generate",
        json={
            "sessionId": "c",
            "preferences": {
                "genre": "gothic",
                "mood": "dark",
                "length": "medium",
                "userName": "Ash",
            },
        },
    )
    data = res.json()
    assert data["totalParts"] == 3 and data["currentPart"] == 1
    assert data["title"] == "The Whispering Stair"
    assert data["segment"]["choices"][-1]["text"] == "Continue to Part 2"

    # Node crashed here: custom-story choices had no scenes behind them.
    choice = await client.post(
        "/api/chat/story/choice",
        json={"sessionId": "c", "choiceId": data["segment"]["choices"][0]["id"]},
    )
    assert choice.status_code == 200 and choice.json()["isStoryActive"]

    part2 = (await client.post("/api/chat/story/continue", json={"sessionId": "c"})).json()
    assert part2["currentPart"] == 2
    part3 = (await client.post("/api/chat/story/continue", json={"sessionId": "c"})).json()
    assert part3["currentPart"] == 3
    assert all(not c["text"].startswith("Continue to") for c in part3["segment"]["choices"])
    end = (await client.post("/api/chat/story/continue", json={"sessionId": "c"})).json()
    assert end["isStoryActive"] is False and end["segment"]["id"] == "story-complete"
    gone = await client.post("/api/chat/story/continue", json={"sessionId": "c"})
    assert gone.status_code == 400


async def test_story_uses_fallback_text_when_ai_is_down(client, fake_ai):
    fake_ai.fail = True
    res = await client.post(
        "/api/chat/story/generate",
        json={
            "sessionId": "f",
            "preferences": {
                "genre": "horror",
                "mood": "frightening",
                "length": "short",
                "userName": "Kit",
            },
        },
    )
    segment = res.json()["segment"]
    assert segment["text"].startswith("Kit approaches the crumbling gates")
    assert len(segment["choices"]) == 3


async def test_story_context_reaches_the_chat(client, fake_ai):
    await client.post("/api/chat/story/start", json={"sessionId": "s", "storyId": "lonely_spirit"})
    await client.post("/api/chat/send", json={"content": "Who is she?", "sessionId": "s"})
    assert 'playing the story "The Lonely Reader"' in fake_ai.last["system"]


async def test_invalid_preferences_rejected(client):
    res = await client.post(
        "/api/chat/story/generate",
        json={
            "sessionId": "x",
            "preferences": {"genre": "comedy", "mood": "dark", "length": "short"},
        },
    )
    assert res.status_code == 422
