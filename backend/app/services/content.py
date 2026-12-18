"""Static content (ghost personalities, built-in stories), loaded once from JSON files."""

import json
from functools import lru_cache
from importlib import resources
from typing import Any

DEFAULT_PERSONALITY_ID = "casper"


def _load(name: str) -> Any:
    return json.loads(resources.files("app.content").joinpath(name).read_text(encoding="utf-8"))


@lru_cache
def personalities() -> list[dict[str, Any]]:
    return _load("personalities.json")


@lru_cache
def _personality_index() -> dict[str, dict[str, Any]]:
    return {p["id"]: p for p in personalities()}


def has_personality(personality_id: str | None) -> bool:
    """Return True if personality_id matches a built-in personality."""
    return bool(personality_id) and personality_id in _personality_index()


def get_personality(personality_id: str | None) -> dict[str, Any]:
    """The requested personality, or the default one for unknown ids."""
    index = _personality_index()
    return index.get(personality_id or "", index[DEFAULT_PERSONALITY_ID])


def public_personality(p: dict[str, Any]) -> dict[str, Any]:
    """The fields the frontend shows. The system prompt stays on the server."""
    keys = (
        "id",
        "name",
        "emoji",
        "color",
        "description",
        "backstory",
        "responseStyle",
        "voiceSettings",
        "specialAbilities",
        "emotionalIntelligence",
    )
    return {k: p.get(k) for k in keys}


@lru_cache
def stories() -> dict[str, Any]:
    return _load("stories.json")


def built_in_story(story_id: str) -> dict[str, Any] | None:
    return next((s for s in stories()["builtIn"] if s["id"] == story_id), None)
