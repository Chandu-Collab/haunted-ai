from tests.conftest import signup

GHOST = {"name": "Wailing Wendy", "backstory": "Lost at sea", "emoji": "🌊", "color": "#123456"}


async def test_ghost_profiles_owner_rules(client):
    owner = await signup(client, "owner@example.com")
    other = await signup(client, "other@example.com")

    assert (await client.post("/api/ghosts", json=GHOST)).status_code == 401
    created = await client.post("/api/ghosts", json=GHOST, headers=owner["headers"])
    assert created.status_code == 201
    ghost = created.json()
    assert ghost["createdBy"] == owner["id"]
    assert ghost["appearance"] == {"color": "#123456", "emoji": "🌊"}

    duplicate = await client.post("/api/ghosts", json=GHOST, headers=other["headers"])
    assert duplicate.status_code == 400

    forbidden = await client.put(
        f"/api/ghosts/{ghost['id']}", json={"backstory": "hacked"}, headers=other["headers"]
    )
    assert forbidden.status_code == 403
    updated = await client.put(
        f"/api/ghosts/{ghost['id']}", json={"emoji": "👻"}, headers=owner["headers"]
    )
    assert updated.json()["appearance"]["emoji"] == "👻"

    clone = await client.post(
        f"/api/ghosts/{ghost['id']}/clone", json={"name": "Wendy II"}, headers=other["headers"]
    )
    assert clone.status_code == 201 and clone.json()["createdBy"] == other["id"]

    listed = (await client.get(f"/api/ghosts?createdBy={owner['id']}")).json()
    assert [g["name"] for g in listed] == ["Wailing Wendy"]

    assert (
        await client.post(f"/api/ghosts/{ghost['id']}/stats", json={"sessionLength": 120})
    ).status_code == 401
    stats = await client.post(
        f"/api/ghosts/{ghost['id']}/stats",
        json={"sessionLength": 120, "rating": 5},
        headers=owner["headers"],
    )
    assert stats.status_code == 200
    assert stats.json()["stats"]["timesUsed"] == 1
    assert stats.json()["stats"]["userRating"] == 5.0
    stats_other = await client.post(
        f"/api/ghosts/{ghost['id']}/stats",
        json={"sessionLength": 60, "rating": 3},
        headers=other["headers"],
    )
    assert stats_other.json()["stats"]["timesUsed"] == 2
    assert stats_other.json()["stats"]["userRating"] == 4.0
    # B22: rater user IDs must never be exposed in public responses
    assert "ratingsByUser" not in stats_other.json()["stats"]
    fetched = (await client.get(f"/api/ghosts/{ghost['id']}")).json()
    assert "ratingsByUser" not in (fetched.get("stats") or {})

    assert (
        await client.delete(f"/api/ghosts/{ghost['id']}", headers=other["headers"])
    ).status_code == 403
    assert (
        await client.delete(f"/api/ghosts/{ghost['id']}", headers=owner["headers"])
    ).status_code == 200
    assert (await client.get(f"/api/ghosts/{ghost['id']}")).status_code == 404


async def test_rooms(client):
    owner = await signup(client, "owner@example.com")
    guest = await signup(client, "guest@example.com")

    public = await client.post(
        "/api/rooms", json={"name": "Crypt", "maxParticipants": 2}, headers=owner["headers"]
    )
    assert public.status_code == 201 and public.json()["participantCount"] == 1
    room_id = public.json()["id"]

    joined = await client.post(
        "/api/rooms/join",
        json={"roomId": room_id, "userId": guest["id"]},
        headers=guest["headers"],
    )
    assert joined.json()["participantCount"] == 2

    third = await signup(client, "third@example.com")
    full = await client.post("/api/rooms/join", json={"roomId": room_id}, headers=third["headers"])
    assert full.status_code == 400

    private = await client.post(
        "/api/rooms",
        json={"name": "Secret Attic", "privacy": "invite_only"},
        headers=owner["headers"],
    )
    code = private.json()["inviteCode"]
    assert code and len(code) == 8
    listed = (await client.get("/api/rooms")).json()
    assert [r["name"] for r in listed] == ["Crypt"]
    assert "inviteCode" not in listed[0]

    by_code = await client.post(
        "/api/rooms/join-invite", json={"inviteCode": code.lower()}, headers=guest["headers"]
    )
    assert by_code.json()["name"] == "Secret Attic"

    not_owner = await client.post(
        "/api/rooms/decorate",
        json={"roomId": room_id, "decorations": {"wallpaper": "x"}},
        headers=guest["headers"],
    )
    assert not_owner.status_code == 403
    decorated = await client.post(
        "/api/rooms/decorate",
        json={"roomId": room_id, "decorations": {"wallpaper": "x"}},
        headers=owner["headers"],
    )
    assert decorated.json()["decorations"] == {"wallpaper": "x"}


async def test_wallpaper_upload_validates_images(client):
    user = await signup(client)
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 100
    ok = await client.post(
        "/api/rooms/upload-wallpaper",
        files={"image": ("bg.png", png, "image/png")},
        data={"roomId": "1"},
        headers=user["headers"],
    )
    url = ok.json()["url"]
    assert url.startswith("/uploads/room-wallpapers/") and url.endswith(".png")
    assert (await client.get(url)).content == png

    fake = await client.post(
        "/api/rooms/upload-wallpaper",
        files={"image": ("evil.png", b"<script>alert(1)</script>", "image/png")},
        headers=user["headers"],
    )
    assert fake.status_code == 400
    wrong_type = await client.post(
        "/api/rooms/upload-wallpaper",
        files={"image": ("x.svg", b"<svg/>", "image/svg+xml")},
        headers=user["headers"],
    )
    assert wrong_type.status_code == 400


async def test_session_progress(client):
    user = await signup(client)
    other = await signup(client, "other@example.com")
    fresh = (await client.get("/api/interactions/sess-9")).json()
    assert fresh["energy"] == 80 and fresh["achievements"] == []

    assert (await client.patch("/api/interactions/sess-9", json={"energy": 5})).status_code == 401
    patched = await client.patch(
        "/api/interactions/sess-9",
        json={
            "energy": 150,
            "addAchievements": [{"id": "first", "title": "First"}],
            "addRooms": ["attic", "attic", "crypt"],
        },
        headers=user["headers"],
    )
    data = patched.json()
    assert data["energy"] == 100 and data["roomsVisited"] == ["attic", "crypt"]
    assert data["userId"] == user["id"]

    stolen = await client.get("/api/interactions/sess-9", headers=other["headers"])
    assert stolen.status_code == 403


async def test_members_can_reopen_private_rooms(client):
    owner = await signup(client, "owner@example.com")
    stranger = await signup(client, "stranger@example.com")
    res = await client.post(
        "/api/rooms",
        json={"name": "Crypt", "type": "group_chat", "privacy": "invite_only"},
        headers=owner["headers"],
    )
    room = res.json()
    join = {"roomId": room["id"]}
    assert (
        await client.post("/api/rooms/join", json=join, headers=owner["headers"])
    ).status_code == 200
    denied = await client.post("/api/rooms/join", json=join, headers=stranger["headers"])
    assert denied.status_code == 403
    invite = {"inviteCode": room["inviteCode"]}
    await client.post("/api/rooms/join-invite", json=invite, headers=stranger["headers"])
    again = await client.post("/api/rooms/join", json=join, headers=stranger["headers"])
    assert again.status_code == 200
