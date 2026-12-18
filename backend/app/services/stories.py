"""Interactive stories: scripted openings, AI-written scenes, progress saved in the database.

Fixes over the Node version: story state survives restarts, choices that had no scripted
scene are written by the AI instead of ending the story, and custom-story choices work.
"""

import random
import re
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import StorySession
from app.services import content
from app.services.ai import AIError, AIProvider, GenerationOptions, single

Genre = Literal[
    "horror",
    "mystery",
    "romance",
    "adventure",
    "psychological",
    "gothic",
    "supernatural",
    "thriller",
]
Mood = Literal[
    "suspenseful",
    "mysterious",
    "frightening",
    "melancholic",
    "hopeful",
    "romantic",
    "dark",
    "whimsical",
    "intense",
    "peaceful",
]
Length = Literal["short", "medium", "long"]
ConsequenceMood = Literal[
    "brave", "curious", "cautious", "fearful", "compassionate", "aggressive", "playful"
]

_HISTORY_KEPT = 8
_CONTINUE_WORD = re.compile(r"\bcontinu\w*", re.IGNORECASE)


class SceneChoice(BaseModel):
    text: str = Field(description="What the reader can do next, in under 12 words")
    consequenceMood: ConsequenceMood


class Scene(BaseModel):
    title: str = Field(default="", description="Story title; only needed for the first scene")
    text: str = Field(description="The scene, 80 to 160 words, second person, present tense")
    atmosphere: str = Field(description="One short line describing the atmosphere")
    emotionalIntensity: Literal["low", "medium", "high"]
    choices: list[SceneChoice] = Field(description="Exactly 3 choices, or none for an ending")


def available_stories() -> list[dict[str, Any]]:
    keys = (
        "id",
        "title",
        "description",
        "genre",
        "primaryMood",
        "difficulty",
        "estimatedLength",
        "themes",
    )
    return [{k: s.get(k) for k in keys} for s in content.stories()["builtIn"]]


def _segment(scene_id: str, scene: Scene, mood: str, genre: str | None) -> dict[str, Any]:
    choices = [
        {
            "id": f"{scene_id}-c{i + 1}",
            # The frontend treats any choice mentioning "continue" as a part change.
            "text": _CONTINUE_WORD.sub("press on", c.text),
            "nextSegmentId": "ai",
            "consequenceMood": c.consequenceMood,
        }
        for i, c in enumerate(scene.choices[:3])
    ]
    return {
        "id": scene_id,
        "text": scene.text,
        "choices": choices,
        "mood": mood,
        "atmosphere": scene.atmosphere,
        "genre": genre,
        "emotionalIntensity": scene.emotionalIntensity,
    }


def _fallback_scene(state: dict[str, Any], *, opening: bool, ending: bool) -> Scene:
    pools = content.stories()["fallback"]
    if ending:
        return Scene(
            text=random.choice(pools["endings"]),
            atmosphere="A sense of completion",
            emotionalIntensity="low",
            choices=[],
        )
    if opening:
        genre_line = pools["openingByGenre"].get(state["genre"], "steps into the unknown")
        text = f"{state['playerName']} {genre_line}. {pools['moodLine'].get(state['mood'], '')}"
    else:
        text = random.choice(pools["continueLines"])
    return Scene(
        title=state.get("title") or "A Tale From Beyond",
        text=text,
        atmosphere=content.stories()["atmosphereByMood"].get(state["mood"], "eerie"),
        emotionalIntensity="medium",
        choices=[SceneChoice(**c) for c in pools["choices"]],
    )


async def _write_scene(
    ai: AIProvider, state: dict[str, Any], *, instruction: str, opening: bool, ending: bool
) -> Scene:
    so_far = "\n".join(
        f"- {h['text'][:400]}" + (f"\n  The reader chose: {h['choice']}" if h.get("choice") else "")
        for h in state["history"][-_HISTORY_KEPT:]
    )
    system = (
        f"You narrate an interactive {state['genre']} story with a {state['mood']} mood "
        f"for a spooky storytelling app. The reader is {state['playerName']}. Write vivid, "
        "atmospheric scenes in second person and present tense. Keep content suitable for "
        "teenagers: suspense and dread, no graphic gore or sexual content. Never use the word "
        "'continue' in a choice."
    )
    prompt = f"Story: {state['title'] or 'a new, untitled tale'}\n"
    if state.get("premise"):
        prompt += f"Premise: {state['premise']}\n"
    if so_far:
        prompt += f"What has happened so far:\n{so_far}\n"
    prompt += instruction
    if ending:
        prompt += "\nThis scene is the ending: resolve the story and give no choices."
    elif opening:
        prompt += "\nAlso give the story a short, evocative title."
    try:
        scene = await ai.generate_json(
            single(prompt),
            Scene,
            system=system,
            options=GenerationOptions(temperature=1.0, max_output_tokens=2048),
        )
    except AIError:
        return _fallback_scene(state, opening=opening, ending=ending)
    if ending:
        scene.choices = []
    elif not scene.choices:
        scene.choices = _fallback_scene(state, opening=False, ending=False).choices
    return scene


def _with_part_choice(segment: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    if state["isMultiPart"] and state["currentPart"] < state["totalParts"] and segment["choices"]:
        next_part = state["currentPart"] + 1
        segment["choices"].append(
            {
                "id": "continue-next-part",
                "text": f"Continue to Part {next_part}",
                "nextSegmentId": f"part-{next_part}",
                "consequenceMood": "curious",
            }
        )
    return segment


async def _save(db: AsyncSession, session_id: str, state: dict[str, Any]) -> None:
    record = await db.get(StorySession, session_id)
    if record is None:
        db.add(StorySession(session_id=session_id, state=state))
    else:
        record.state = state
    await db.commit()


async def _load_active(db: AsyncSession, session_id: str) -> dict[str, Any] | None:
    record = await db.get(StorySession, session_id)
    if record is None or not record.state.get("active"):
        return None
    return dict(record.state)


async def start_built_in(
    db: AsyncSession, session_id: str, story_id: str, user_name: str | None
) -> dict[str, Any] | None:
    story = content.built_in_story(story_id)
    if story is None:
        return None
    first = dict(story["segments"][0])
    if user_name:
        first["text"] = first["text"].replace("calling your name", f'calling "{user_name}"')
    state = {
        "active": True,
        "kind": "builtin",
        "storyId": story_id,
        "title": story["title"],
        "premise": story["description"],
        "genre": story["genre"],
        "mood": story["primaryMood"],
        "playerName": user_name or "the visitor",
        "isMultiPart": False,
        "currentPart": 1,
        "totalParts": 1,
        "storyLength": story.get("estimatedLength", "medium"),
        "scenesInPart": 1,
        "segment": first,
        "history": [{"text": first["text"]}],
    }
    await _save(db, session_id, state)
    return first


async def choose(
    db: AsyncSession, ai: AIProvider, session_id: str, choice_id: str
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Apply a choice. Returns (next segment or None if the story ended, state)."""
    state = await _load_active(db, session_id)
    if state is None:
        return None, None
    choice = next((c for c in state["segment"]["choices"] if c["id"] == choice_id), None)
    if choice is None:
        return None, state

    history = [*state["history"]]
    history[-1] = {**history[-1], "choice": choice["text"]}
    state["history"] = history

    scripted = None
    if state["kind"] == "builtin":
        story = content.built_in_story(state["storyId"]) or {"segments": []}
        scripted = next((s for s in story["segments"] if s["id"] == choice["nextSegmentId"]), None)

    state["scenesInPart"] += 1
    if state["kind"] == "builtin":
        ending = state["scenesInPart"] >= content.stories()["maxBuiltInScenes"]
    else:
        per_part = content.stories()["scenesPerPartByLength"].get(state["storyLength"], 2)
        ending = state["currentPart"] >= state["totalParts"] and state["scenesInPart"] > per_part

    if scripted and not ending:
        segment = dict(scripted)
    else:
        scene = await _write_scene(
            ai,
            state,
            instruction=f"Write the next scene, following from the reader's choice: "
            f"{choice['text']}.",
            opening=False,
            ending=ending,
        )
        segment = _segment(f"scene-{len(history) + 1}", scene, state["mood"], state["genre"])
        segment = _with_part_choice(segment, state)

    state["segment"] = segment
    state["history"] = [*state["history"], {"text": segment["text"]}][-_HISTORY_KEPT * 2 :]
    if not segment["choices"]:
        state["active"] = False
    await _save(db, session_id, state)
    return segment, state


async def generate_custom(
    db: AsyncSession,
    ai: AIProvider,
    session_id: str,
    *,
    genre: str,
    mood: str,
    length: str,
    player_name: str,
) -> dict[str, Any]:
    total_parts = content.stories()["partsByLength"][length]
    state = {
        "active": True,
        "kind": "custom",
        "storyId": f"custom-{genre}-{mood}-{length}",
        "title": "",
        "premise": "",
        "genre": genre,
        "mood": mood,
        "playerName": player_name,
        "isMultiPart": total_parts > 1,
        "currentPart": 1,
        "totalParts": total_parts,
        "storyLength": length,
        "scenesInPart": 1,
        "history": [],
    }
    scene = await _write_scene(
        ai,
        state,
        instruction="Write the opening scene that sets up the mystery or conflict.",
        opening=True,
        ending=False,
    )
    state["title"] = scene.title or "A Tale From Beyond"
    state["premise"] = scene.text[:300]
    segment = _with_part_choice(_segment("scene-1", scene, mood, genre), state)
    state["segment"] = segment
    state["history"] = [{"text": segment["text"]}]
    await _save(db, session_id, state)
    return {"segment": segment, "state": state}


async def continue_part(
    db: AsyncSession, ai: AIProvider, session_id: str
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    state = await _load_active(db, session_id)
    if state is None or not state["isMultiPart"]:
        return None
    ending = state["currentPart"] >= state["totalParts"]
    if not ending:
        state["currentPart"] += 1
        state["scenesInPart"] = 1
    instruction = (
        f"Write the opening scene of part {state['currentPart']} of {state['totalParts']}. "
        "Raise the stakes and move the story forward."
        if not ending
        else "Write the final scene."
    )
    scene = await _write_scene(ai, state, instruction=instruction, opening=False, ending=ending)
    scene_id = "story-complete" if ending else f"part-{state['currentPart']}"
    segment = _with_part_choice(_segment(scene_id, scene, state["mood"], state["genre"]), state)
    state["segment"] = segment
    state["history"] = [*state["history"], {"text": segment["text"]}][-_HISTORY_KEPT * 2 :]
    if ending or not segment["choices"]:
        state["active"] = False
    await _save(db, session_id, state)
    return segment, state


async def chat_context(db: AsyncSession, session_id: str) -> str:
    """A note for the chat prompt when the visitor is in the middle of a story."""
    state = await _load_active(db, session_id)
    if state is None:
        return ""
    return (
        f'The visitor is playing the story "{state["title"]}" ({state["genre"]}, '
        f"{state['mood']}). The latest scene was: {state['segment']['text'][:300]}"
    )
