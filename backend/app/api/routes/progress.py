"""Energy, achievements and visited rooms per chat session (`/api/interactions`)."""

from fastapi import APIRouter, HTTPException, Path, status

from app.api.deps import DB, CurrentUser, OptionalUser
from app.models import SessionProgress, User
from app.schemas import ProgressOut, ProgressPatch, ProgressPut

router = APIRouter(prefix="/api/interactions", tags=["progress"])

SessionPath = Path(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.:-]+$")


async def _load(db, session_id: str, user: User | None) -> SessionProgress:
    record = await db.get(SessionProgress, session_id)
    if record is None:
        record = SessionProgress(
            session_id=session_id,
            energy=80,
            achievements=[],
            rooms_visited=[],
            meta={},
            user_id=user.id if user else None,
        )
        db.add(record)
        return record
    if record.user_id and (user is None or record.user_id != user.id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This session belongs to another user")
    if record.user_id is None and user is not None:
        record.user_id = user.id  # a visitor who logs in claims their session
    return record


@router.get("/{session_id}", response_model=ProgressOut)
async def get_progress(db: DB, user: OptionalUser, session_id: str = SessionPath):
    record = await _load(db, session_id, user)
    await db.commit()
    return record


@router.post("/{session_id}", response_model=ProgressOut)
async def replace_progress(
    body: ProgressPut, db: DB, user: CurrentUser, session_id: str = SessionPath
):
    record = await _load(db, session_id, user)
    if body.energy is not None:
        record.energy = max(0, min(100, body.energy))
    if body.achievements is not None:
        record.achievements = body.achievements
    if body.rooms_visited is not None:
        record.rooms_visited = body.rooms_visited
    if body.meta is not None:
        record.meta = body.meta
    await db.commit()
    return record


@router.patch("/{session_id}", response_model=ProgressOut)
async def merge_progress(
    body: ProgressPatch, db: DB, user: CurrentUser, session_id: str = SessionPath
):
    record = await _load(db, session_id, user)
    if body.energy is not None:
        record.energy = max(0, min(100, body.energy))
    if body.add_achievements:
        by_id = {a.get("id"): a for a in record.achievements or []}
        by_id.update({a.get("id"): a for a in body.add_achievements})
        record.achievements = list(by_id.values())
    if body.add_rooms:
        record.rooms_visited = list(dict.fromkeys([*(record.rooms_visited or []), *body.add_rooms]))
    if body.meta:
        record.meta = {**(record.meta or {}), **body.meta}
    await db.commit()
    return record
