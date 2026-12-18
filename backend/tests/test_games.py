async def test_trivia_and_riddle(client, fake_ai):
    trivia = (await client.post("/api/games/trivia", json={"difficulty": "hard"})).json()
    assert trivia["answer"] in trivia["options"]
    riddle = (await client.post("/api/games/riddle", json={"includeHint": True})).json()
    assert riddle["answer"] == "ghost"  # trimmed and lower-cased for matching

    fake_ai.fail = True
    trivia = (await client.post("/api/games/trivia", json={})).json()
    assert trivia["answer"] in trivia["options"]
    assert (await client.post("/api/games/riddle", json={})).json()["answer"]


async def test_memory_sequence_lengths(client):
    for difficulty, length in {"easy": 3, "medium": 5, "hard": 7, "nightmare": 9}.items():
        data = (await client.post("/api/games/memory", json={"difficulty": difficulty})).json()
        assert len(data["sequence"]) == length == len(set(data["sequence"]))


async def test_fortune_spell_room(client, fake_ai):
    assert (await client.get("/api/games/fortune")).json()["fortune"]
    spell = await client.post("/api/games/spell", json={"spell": "summon the demon of hell"})
    assert spell.status_code == 200  # horror words are fine in a horror game
    assert "summon the demon" in fake_ai.last["turns"][0].text
    forbidden = await client.post("/api/games/spell", json={"spell": "make a bomb"})
    assert forbidden.status_code == 400
    room = await client.post("/api/games/room-description", json={"room": "the attic"})
    assert room.json()["description"]


async def test_translate(client, fake_ai):
    res = await client.post(
        "/api/translate-message", json={"text": "Hello", "targetLang": "Spanish"}
    )
    assert res.json()["translatedText"].startswith("Boo!")
    fake_ai.fail = True
    res = await client.post(
        "/api/translate-message", json={"text": "Hello", "targetLang": "Spanish"}
    )
    assert res.status_code == 503
