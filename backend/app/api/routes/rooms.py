import secrets
import string

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import DB, CurrentUser, SettingsDep, ensure_self
from app.core.rate_limit import limit
from app.db.base import utcnow
from app.models import Room, RoomMember, User
from app.schemas import (
    CreateRoomBody,
    DecorateBody,
    JoinInviteBody,
    JoinRoomBody,
    RoomDetailOut,
    RoomOut,
)
from app.services.storage import save_room_wallpaper

router = APIRouter(prefix="/api/rooms", tags=["rooms"])

_IMAGE_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
}
# Magic bytes, so a file can't claim to be an image without being one.
_SIGNATURES = (b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"RIFF", b"GIF87a", b"GIF89a")


async def _member_count(db, room_id: int) -> int:
    return (
        await db.scalar(
            select(func.count()).select_from(RoomMember).where(RoomMember.room_id == room_id)
        )
        or 0
    )


async def _room_out(db, room: Room, model=RoomOut):
    out = model.model_validate(room)
    out.participant_count = await _member_count(db, room.id)
    return out


async def _get(db, room_id: int) -> Room:
    room = await db.get(Room, room_id)
    if room is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Room not found")
    return room


async def _join(db, room: Room, user_id: str) -> None:
    exists = await db.scalar(
        select(RoomMember.id).where(RoomMember.room_id == room.id, RoomMember.user_id == user_id)
    )
    if exists:
        return
    if await _member_count(db, room.id) >= room.max_participants:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Room is full")
    db.add(RoomMember(room_id=room.id, user_id=user_id))
    await db.commit()


@router.get("", response_model=list[RoomOut])
async def list_rooms(
    db: DB,
    settings: SettingsDep,
    type_: str | None = Query(default=None, alias="type"),
) -> list[RoomOut]:
    statement = select(Room).where(Room.privacy == "public")
    if type_:
        statement = statement.where(Room.type == type_)
    rooms = (
        await db.scalars(
            statement.order_by(Room.updated_at.desc()).limit(settings.rooms_list_limit)
        )
    ).all()
    return [await _room_out(db, r) for r in rooms]


@router.post("", status_code=status.HTTP_201_CREATED, response_model=RoomDetailOut)
async def create_room(
    body: CreateRoomBody, user: CurrentUser, db: DB, settings: SettingsDep
) -> RoomDetailOut:
    if await db.scalar(select(Room.id).where(Room.name == body.name)):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Room already exists")
    invite_code = None
    if body.privacy != "public":
        alphabet = string.ascii_uppercase + string.digits
        invite_code = "".join(
            secrets.choice(alphabet) for _ in range(settings.room_invite_code_length)
        )
    room = Room(
        **body.model_dump(),
        invite_code=invite_code,
        owner_id=user.id,
        conversation_metrics={
            "totalMessages": 0,
            "activeUsers": 0,
            "avgResponseTime": 0,
            "lastActivity": utcnow().isoformat(),
            "engagementLevel": 0,
        },
    )
    db.add(room)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Room already exists") from exc
    db.add(RoomMember(room_id=room.id, user_id=user.id))
    await db.commit()
    return await _room_out(db, room, RoomDetailOut)


@router.post("/join", response_model=RoomOut)
async def join_room(body: JoinRoomBody, user: CurrentUser, db: DB) -> RoomOut:
    ensure_self(user, str(body.user_id) if body.user_id is not None else None)
    room = await _get(db, body.room_id)
    is_member = await db.scalar(
        select(RoomMember.id).where(RoomMember.room_id == room.id, RoomMember.user_id == user.id)
    )
    if room.privacy != "public" and not is_member:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This room needs an invite code")
    await _join(db, room, user.id)
    return await _room_out(db, room)


@router.post("/join-invite", response_model=RoomOut)
async def join_by_invite(body: JoinInviteBody, user: CurrentUser, db: DB) -> RoomOut:
    room = await db.scalar(select(Room).where(Room.invite_code == body.invite_code.upper()))
    if room is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invalid invite code")
    await _join(db, room, user.id)
    return await _room_out(db, room)


@router.post("/leave")
async def leave_room(body: JoinRoomBody, user: CurrentUser, db: DB) -> dict:
    membership = await db.scalar(
        select(RoomMember).where(RoomMember.room_id == body.room_id, RoomMember.user_id == user.id)
    )
    if membership:
        await db.delete(membership)
        await db.commit()
    return {"success": True}


@router.post("/decorate")
async def decorate(body: DecorateBody, user: CurrentUser, db: DB) -> dict:
    room = await _get(db, body.room_id)
    if room.owner_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the room's owner can decorate it")
    room.decorations = {**(room.decorations or {}), **body.decorations}
    await db.commit()
    return {"success": True, "decorations": room.decorations}


@router.post("/upload-wallpaper", dependencies=[limit("ai")])
async def upload_wallpaper(
    user: CurrentUser,
    settings: SettingsDep,
    image: UploadFile = File(...),
    room_id: str | None = Form(default=None, alias="roomId"),
) -> dict:
    extension = _IMAGE_TYPES.get(image.content_type or "")
    if extension is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Upload a JPEG, PNG, WebP or GIF image")
    data = await image.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Image is too large")
    if not data.startswith(_SIGNATURES):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "File is not a valid image")

    url = await save_room_wallpaper(settings, data, extension)
    return {"url": url}


@router.get("/{room_id}", response_model=RoomDetailOut)
async def get_room(room_id: int, user: CurrentUser, db: DB) -> RoomDetailOut:
    room = await _get(db, room_id)
    is_member = await db.scalar(
        select(RoomMember.id).where(RoomMember.room_id == room_id, RoomMember.user_id == user.id)
    )
    if room.privacy != "public" and not is_member:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You are not a member of this room")
    detail = await _room_out(db, room, RoomDetailOut)
    if room.owner_id != user.id:
        detail.invite_code = None
    return detail


@router.get("/{room_id}/members")
async def list_room_members(room_id: int, user: CurrentUser, db: DB) -> list[dict]:
    """G2: Return member list for a room."""
    room = await _get(db, room_id)
    is_member = await db.scalar(
        select(RoomMember.id).where(RoomMember.room_id == room_id, RoomMember.user_id == user.id)
    )
    if room.privacy != "public" and not is_member:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You are not a member of this room")
    rows = (
        await db.execute(
            select(User.id, User.nickname, User.avatar_url, RoomMember.joined_at)
            .join(RoomMember, RoomMember.user_id == User.id)
            .where(RoomMember.room_id == room_id)
            .order_by(RoomMember.joined_at.asc())
        )
    ).all()
    return [
        {
            "id": r.id,
            "nickname": r.nickname or "Spirit Visitor",
            "avatarUrl": r.avatar_url,
            "joinedAt": r.joined_at.isoformat(),
        }
        for r in rows
    ]
