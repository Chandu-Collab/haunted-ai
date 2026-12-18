from fastapi import APIRouter, HTTPException, status

from app.api.deps import Games
from app.core.rate_limit import limit
from app.schemas import DifficultyBody, RoomDescriptionBody, SpellBody, TranslateBody
from app.services.ai import AIError

router = APIRouter(tags=["games"], dependencies=[limit("ai")])


@router.post("/api/games/trivia")
async def trivia(body: DifficultyBody, games: Games) -> dict:
    result = await games.trivia(body.difficulty, body.include_hint)
    return result.model_dump(exclude_none=True)


@router.post("/api/games/riddle")
async def riddle(body: DifficultyBody, games: Games) -> dict:
    result = await games.riddle(body.difficulty, body.include_hint)
    return result.model_dump(exclude_none=True)


@router.post("/api/games/memory")
async def memory(body: DifficultyBody, games: Games) -> dict:
    return {"sequence": games.memory_sequence(body.difficulty)}


@router.get("/api/games/fortune")
async def fortune(games: Games) -> dict:
    return {"fortune": (await games.fortune()).strip()}


@router.post("/api/games/spell")
async def spell(body: SpellBody, games: Games) -> dict:
    if not games.spell_allowed(body.spell):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That spell is forbidden. Try another!")
    return {"result": (await games.cast_spell(body.spell)).strip()}


@router.post("/api/games/room-description")
async def room_description(body: RoomDescriptionBody, games: Games) -> dict:
    return {"description": (await games.room_description(body.room)).strip()}


@router.post("/api/translate-message")
async def translate(body: TranslateBody, games: Games) -> dict:
    try:
        translated = await games.translate(body.text, body.target_lang)
    except AIError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Translation unavailable") from exc
    return {"translatedText": translated.strip()}
