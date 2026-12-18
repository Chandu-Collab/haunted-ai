from typing import get_args

from fastapi import APIRouter, HTTPException, status

from app.api.deps import AI, DB
from app.core.rate_limit import limit
from app.schemas import ContinueStoryBody, GenerateStoryBody, StartStoryBody, StoryChoiceBody
from app.services import content, stories

router = APIRouter(prefix="/api/chat", tags=["stories"])


def _progress(state: dict) -> dict:
    return {
        "currentPart": state["currentPart"],
        "totalParts": state["totalParts"],
        "storyLength": state["storyLength"],
        "isMultiPart": state["isMultiPart"],
        "title": state["title"],
    }


@router.get("/stories")
async def available() -> list[dict]:
    return stories.available_stories()


@router.get("/story-options")
async def story_options() -> dict:
    """H3, H4, D5: Single source of truth for story genres, moods, lengths and part counts."""
    return {
        "genres": list(get_args(stories.Genre)),
        "moods": list(get_args(stories.Mood)),
        "lengths": list(get_args(stories.Length)),
        "partsByLength": content.stories().get(
            "partsByLength", {"short": 1, "medium": 3, "long": 5}
        ),
    }


@router.post("/story/start")
async def start(body: StartStoryBody, db: DB) -> dict:
    segment = await stories.start_built_in(db, body.session_id, body.story_id, body.user_name)
    if segment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Story not found")
    return {"segment": segment, "isStoryActive": True}


@router.post("/story/choice", dependencies=[limit("ai")])
async def choice(body: StoryChoiceBody, db: DB, ai: AI) -> dict:
    segment, state = await stories.choose(db, ai, body.session_id, body.choice_id)
    if state is None:
        return {
            "segment": None,
            "isStoryActive": False,
            "message": "There is no story in progress. Start a new one.",
        }
    if segment is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That choice is not available")
    return {"segment": segment, "isStoryActive": state["active"], **_progress(state)}


@router.post("/story/generate", dependencies=[limit("ai")])
async def generate(body: GenerateStoryBody, db: DB, ai: AI) -> dict:
    prefs = body.preferences
    result = await stories.generate_custom(
        db,
        ai,
        body.session_id,
        genre=prefs.genre,
        mood=prefs.mood,
        length=prefs.length,
        player_name=prefs.user_name or "mysterious visitor",
    )
    return {
        "success": True,
        "segment": result["segment"],
        "isStoryActive": True,
        **_progress(result["state"]),
    }


@router.post("/story/continue", dependencies=[limit("ai")])
async def continue_story(body: ContinueStoryBody, db: DB, ai: AI) -> dict:
    result = await stories.continue_part(db, ai, body.session_id)
    if result is None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "No active multi-part story found or story is complete"
        )
    segment, state = result
    return {
        "success": True,
        "segment": segment,
        "isStoryActive": state["active"],
        **_progress(state),
    }
