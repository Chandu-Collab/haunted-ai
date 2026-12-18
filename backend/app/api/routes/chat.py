import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from sqlalchemy import select

from app.api.deps import AI, DB, Chat, Games, OptionalUser, SettingsDep, Weather
from app.core.rate_limit import limit
from app.models import ChatMessage, Room, RoomMember
from app.schemas import (
    AnalyzeImageBody,
    MessageOut,
    SendMessageBody,
    SendMessageResponse,
    SpiritualAtmosphereBody,
)
from app.services import content, images
from app.services.chat import InvalidImage, decode_image
from app.services.weather import weather_prompt

router = APIRouter(prefix="/api/chat", tags=["chat"])


async def _ensure_scope_access(
    db, session_id: str | None, room_id: int | None, user
) -> None:
    """B12: Ensure only the session owner reads a user-owned session, and only members
    read non-public rooms."""
    if session_id:
        owner_id = await db.scalar(
            select(ChatMessage.user_id)
            .where(ChatMessage.session_id == session_id, ChatMessage.user_id.is_not(None))
            .limit(1)
        )
        if owner_id is not None and (user is None or user.id != owner_id):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, "You do not have access to this conversation"
            )
    if room_id is not None:
        room = await db.get(Room, room_id)
        if room is not None and room.privacy != "public":
            if user is None:
                raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Login required for this room")
            is_member = await db.scalar(
                select(RoomMember.id).where(
                    RoomMember.room_id == room_id, RoomMember.user_id == user.id
                )
            )
            if not is_member:
                raise HTTPException(
                    status.HTTP_403_FORBIDDEN, "You are not a member of this room"
                )


def _scope_filter(session_id: str | None, room_id: int | None):
    """Search and export must be scoped: no listing every visitor's messages."""
    if not session_id and room_id is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "sessionId or roomId is required")
    conditions = []
    if session_id:
        conditions.append(ChatMessage.session_id == session_id)
    if room_id is not None:
        conditions.append(ChatMessage.room_id == room_id)
    return conditions


async def _latest(db, session_id: str, limit: int) -> list[ChatMessage]:
    rows = await db.scalars(
        select(ChatMessage)
        .where(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.created_at.desc(), ChatMessage.is_ghost.desc())
        .limit(limit)
    )
    return list(reversed(rows.all()))


@router.get("/personalities")
async def personalities() -> list[dict]:
    return [content.public_personality(p) for p in content.personalities()]


@router.get("/history/{session_id}", response_model=list[MessageOut])
async def history(
    session_id: str, db: DB, settings: SettingsDep, user: OptionalUser
) -> list[MessageOut]:
    await _ensure_scope_access(db, session_id, None, user)
    return [
        MessageOut.of(m) for m in await _latest(db, session_id, settings.chat_history_limit)
    ]


async def _prepare(body: SendMessageBody, chat, db, settings, user):
    # B18: Prevent sending into another user's session.
    await _ensure_scope_access(db, body.session_id, None, user)
    image = None
    if body.image_base64:
        try:
            image = decode_image(body.image_base64, settings.max_image_base64_chars)
        except InvalidImage as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    prepared = await chat.prepare(
        db,
        session_id=body.session_id,
        content_text=body.content.strip(),
        personality_id=body.personality_id,
        language=body.language,
        image=image,
        user_id=user.id if user else None,
    )
    await db.commit()  # the visitor's message is saved even if the reply fails later
    return prepared


@router.post("/send", response_model=SendMessageResponse, dependencies=[limit("chat")])
async def send(
    body: SendMessageBody, chat: Chat, db: DB, settings: SettingsDep, user: OptionalUser
) -> SendMessageResponse:
    prepared = await _prepare(body, chat, db, settings, user)
    reply = await chat.generate(prepared)
    ghost = await chat.finish(db, prepared, reply)
    messages = await _latest(db, body.session_id, settings.chat_history_limit)
    return SendMessageResponse(
        messages=[MessageOut.of(m) for m in messages],
        reply=ghost.content,
        analysis=chat.analysis(prepared),
    )


@router.post("/send/stream", dependencies=[limit("chat")])
async def send_stream(
    body: SendMessageBody,
    request: Request,
    chat: Chat,
    db: DB,
    settings: SettingsDep,
    user: OptionalUser,
) -> StreamingResponse:
    """Same as /send, but streams the reply as Server-Sent Events.

    Events: `token` ({"text": "..."}) while the ghost "types", then `done` with the saved
    message and analysis.
    """
    prepared = await _prepare(body, chat, db, settings, user)
    sessionmaker = request.app.state.sessionmaker

    async def events() -> AsyncIterator[str]:
        parts: list[str] = []
        async for piece in chat.stream(prepared):
            parts.append(piece)
            yield f"event: token\ndata: {json.dumps({'text': piece})}\n\n"
        # The stream outlives the request handler, so it saves with its own session.
        async with sessionmaker() as stream_db:
            ghost = await chat.finish(stream_db, prepared, "".join(parts))
        done = {
            "message": MessageOut.of(ghost).model_dump(mode="json", by_alias=True),
            "analysis": chat.analysis(prepared),
        }
        yield f"event: done\ndata: {json.dumps(done)}\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/search", response_model=list[MessageOut])
async def search(
    db: DB,
    user: OptionalUser,
    q: str | None = Query(default=None, max_length=200),
    session_id: str | None = Query(default=None, alias="sessionId"),
    room_id: int | None = Query(default=None, alias="roomId"),
) -> list[MessageOut]:
    await _ensure_scope_access(db, session_id, room_id, user)
    statement = select(ChatMessage).where(*_scope_filter(session_id, room_id))
    if q:
        escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        statement = statement.where(ChatMessage.content.ilike(f"%{escaped}%", escape="\\"))
    rows = await db.scalars(statement.order_by(ChatMessage.created_at.desc()).limit(50))
    return [MessageOut.of(m) for m in rows.all()]


@router.get("/export")
async def export(
    db: DB,
    user: OptionalUser,
    session_id: str | None = Query(default=None, alias="sessionId"),
    room_id: int | None = Query(default=None, alias="roomId"),
    fmt: str = Query(default="txt", alias="format", pattern="^(txt|json)$"),
):
    await _ensure_scope_access(db, session_id, room_id, user)
    rows = (
        await db.scalars(
            select(ChatMessage)
            .where(*_scope_filter(session_id, room_id))
            .order_by(ChatMessage.created_at, ChatMessage.is_ghost)
            .limit(5000)
        )
    ).all()
    if fmt == "json":
        payload = [MessageOut.of(m).model_dump(mode="json", by_alias=True) for m in rows]
        return JSONResponse(
            content=payload,
            headers={"Content-Disposition": 'attachment; filename="spooky_chat_log.json"'},
        )
    lines = ["👻 Spooky Chat Log", ""]
    for m in rows:
        when = m.created_at.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")
        lines.append(f"[{when}] {'Ghost' if m.is_ghost else 'You'}: {m.content}")
    return PlainTextResponse(
        "\n".join(lines) + "\n",
        headers={"Content-Disposition": 'attachment; filename="spooky_chat_log.txt"'},
    )


@router.get("/greeting", dependencies=[limit("ai")])
async def greeting(games: Games) -> dict:
    return {"greeting": (await games.greeting()).strip()}


@router.get("/weather")
async def weather(
    weather_service: Weather,
    lat: float | None = Query(default=None, ge=-90, le=90),
    lon: float | None = Query(default=None, ge=-180, le=180),
) -> dict:
    data = await weather_service.current(lat, lon)
    return {"weather": data, "prompt": weather_prompt(data)}


@router.post("/spiritual-atmosphere")
async def spiritual_atmosphere(body: SpiritualAtmosphereBody, weather_service: Weather) -> dict:
    w = await weather_service.current(body.lat, body.lon)
    return {
        "success": True,
        "data": {
            "location": w.get("location"),
            "spiritualIntensity": w["spiritualIntensity"],
            "paranormalActivity": w["paranormalActivity"],
            "veilThinness": w["veilThinness"],
            "moonPhase": w["moonPhase"],
            "mood": w["mood"],
            "isNight": w["isNight"],
            "weather": {k: w[k] for k in ("condition", "description", "temperature")},
            "atmosphericFactors": {
                "humidity": w["humidity"],
                "pressure": w["barometricPressure"],
                "windSpeed": w["windSpeed"],
                "visibility": w["visibility"],
            },
            "fetchedAt": datetime.now(UTC).isoformat(),
        },
    }


@router.post("/analyze-image", dependencies=[limit("ai")])
async def analyze_image(body: AnalyzeImageBody, ai: AI, settings: SettingsDep) -> dict:
    try:
        image = decode_image(body.image_base64, settings.max_image_base64_chars)
    except InvalidImage as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    prefs = body.preferences or {}
    analysis = await images.analyze(
        ai,
        image,
        personality_id=body.personality_id,
        genre=prefs.get("genre"),
        mood=prefs.get("mood"),
        depth=prefs.get("analysisDepth", "detailed"),
    )
    return {
        "analysis": analysis.model_dump(),
        "ghostResponsePrompt": images.response_prompt(analysis),
    }
