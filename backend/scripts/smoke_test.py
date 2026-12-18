"""Opt-in end-to-end smoke test against a running Haunted AI FastAPI backend (G7, G8).

Usage:
    python backend/scripts/smoke_test.py --base-url http://127.0.0.1:8000
"""

from __future__ import annotations

import argparse
import sys
import uuid

import httpx


def run(base_url: str) -> None:
    base_url = base_url.rstrip("/")
    email = f"smoke-{uuid.uuid4().hex[:8]}@example.com"
    session_id = f"smoke-{uuid.uuid4().hex[:8]}"

    with httpx.Client(base_url=base_url, timeout=30.0) as client:
        # 1. Health
        r = client.get("/health")
        r.raise_for_status()
        print("OK /health:", r.json())

        # 2. Public config endpoints
        p = client.get("/api/chat/personalities")
        p.raise_for_status()
        assert len(p.json()) >= 1, "Expected at least one personality"
        print(f"OK /api/chat/personalities ({len(p.json())} items)")

        opts = client.get("/api/chat/story-options")
        opts.raise_for_status()
        assert "genres" in opts.json() and "partsByLength" in opts.json()
        print("OK /api/chat/story-options")

        # 3. Auth signup
        auth = client.post(
            "/api/auth/signup", json={"email": email, "password": "smoke-password-1"}
        )
        auth.raise_for_status()
        token = auth.json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        print("OK /api/auth/signup")

        # 4. Chat send + history + JSON export
        chat = client.post(
            "/api/chat/send",
            json={"content": "Hello spirit, this is a smoke test!", "sessionId": session_id},
            headers=headers,
        )
        chat.raise_for_status()
        assert chat.json().get("reply"), "Expected non-empty reply"
        print("OK /api/chat/send")

        hist = client.get(f"/api/chat/history/{session_id}", headers=headers)
        hist.raise_for_status()
        assert len(hist.json()) >= 2
        print("OK /api/chat/history")

        exp = client.get(
            "/api/chat/export", params={"sessionId": session_id, "format": "json"}, headers=headers
        )
        exp.raise_for_status()
        assert isinstance(exp.json(), list)
        print("OK /api/chat/export?format=json")

        # 5. Story options / rooms
        rooms = client.get("/api/rooms")
        rooms.raise_for_status()
        print(f"OK /api/rooms ({len(rooms.json())} public rooms)")

    print("ALL SMOKE CHECKS PASSED")


def main() -> int:
    parser = argparse.ArgumentParser(description="Haunted AI API smoke test")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    run(args.base_url)
    return 0


if __name__ == "__main__":
    sys.exit(main())
