from app.core.security import decode_access_token, hash_password, verify_password
from app.models import User
from tests.conftest import TEST_SECRET, signup

# Produced by the Node server's own code: crypto.scryptSync and jsonwebtoken.sign.
NODE_HASH = (
    "87bbd01f447246312e05890d45856aa1:9e8a289395c145543e290fb90e786f08c9dfe6bf00ea5c85ae7ef4528682"
    "48877d4b025ffb7e9e781bf2e4e51262467c00d54808d8f44ad09b660ccb6e24bb7a"
)
NODE_TOKEN = (
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJ1c2VySWQiOiJub2RlLXVzZXItMSIsImlhdCI6MTc5NzYxOTAwM30."
    "LUAyqGpsf2cGH1a1rBKkFdrXiPBMtwB4D0nvRvyS6Y0"
)


def test_node_password_hashes_verify():
    assert verify_password("correct horse battery", NODE_HASH)
    assert not verify_password("wrong password", NODE_HASH)
    assert not verify_password("anything", "not-a-hash")


def test_new_hashes_round_trip():
    stored = hash_password("hunter2-hunter2")
    assert verify_password("hunter2-hunter2", stored)
    assert not verify_password("hunter3-hunter3", stored)


def test_node_tokens_decode():
    assert decode_access_token(NODE_TOKEN, TEST_SECRET) == "node-user-1"
    assert decode_access_token(NODE_TOKEN, "a-different-secret-a-different-secret") is None


async def test_user_migrated_from_node_can_log_in(client, app):
    async with app.state.sessionmaker() as db:
        db.add(User(id="node-user-1", email="old@example.com", password_hash=NODE_HASH))
        await db.commit()
    res = await client.post(
        "/api/auth/login", json={"email": "OLD@example.com", "password": "correct horse battery"}
    )
    assert res.status_code == 200
    me = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {NODE_TOKEN}"})
    assert me.json()["email"] == "old@example.com"


async def test_signup_login_and_errors(client):
    user = await signup(client)
    duplicate = await client.post(
        "/api/auth/signup", json={"email": "ghost@example.com", "password": "another-pass"}
    )
    assert duplicate.status_code == 409
    assert duplicate.json() == {"error": "User already exists"}

    bad = await client.post(
        "/api/auth/login", json={"email": "ghost@example.com", "password": "wrong-pass"}
    )
    assert bad.status_code == 401

    me = await client.get("/api/auth/me", headers=user["headers"])
    assert me.json()["id"] == user["id"]


async def test_short_password_rejected_with_readable_error(client):
    res = await client.post("/api/auth/signup", json={"email": "a@example.com", "password": "x"})
    assert res.status_code == 422
    assert res.json()["error"] == "Invalid request"


async def test_profile_updates_need_login_and_own_account(client):
    user = await signup(client)
    anonymous = await client.post("/api/auth/nickname", json={"nickname": "Wisp"})
    assert anonymous.status_code == 401

    someone_else = await client.post(
        "/api/auth/nickname",
        json={"userId": "another-user", "nickname": "Wisp"},
        headers=user["headers"],
    )
    assert someone_else.status_code == 403

    ok = await client.post(
        "/api/auth/nickname",
        json={"userId": user["id"], "nickname": "Wisp"},
        headers=user["headers"],
    )
    assert ok.json() == {"success": True, "nickname": "Wisp"}


async def test_rituals(client):
    user = await signup(client)
    await client.post(
        "/api/auth/rituals", json={"greeting": "Hello, spirits"}, headers=user["headers"]
    )
    res = await client.get(f"/api/auth/rituals?userId={user['id']}", headers=user["headers"])
    assert res.json() == {"greeting": "Hello, spirits", "goodbye": None}


async def test_invalid_token_is_rejected_not_ignored(client):
    res = await client.get("/api/interactions/s1", headers={"Authorization": "Bearer nonsense"})
    assert res.status_code == 401
