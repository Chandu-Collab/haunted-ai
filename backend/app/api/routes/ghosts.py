from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import DB, CurrentUser
from app.db.base import utcnow
from app.models import GhostProfile, User
from app.schemas import (
    AppearanceBody,
    CloneGhostBody,
    GhostProfileIn,
    GhostProfileOut,
    GhostProfileUpdate,
    GhostStatsBody,
)

router = APIRouter(prefix="/api/ghosts", tags=["ghosts"])

_FRESH_STATS = {"timesUsed": 0, "averageSessionLength": 0, "favoriteRooms": [], "userRating": 0}


async def _get(db, ghost_id: str) -> GhostProfile:
    ghost = await db.get(GhostProfile, ghost_id)
    if ghost is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ghost profile not found")
    return ghost


def _ensure_owner(ghost: GhostProfile, user: User) -> None:
    if ghost.created_by != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the ghost's creator can change it")


async def _ensure_name_free(db, name: str) -> None:
    if await db.scalar(select(GhostProfile.id).where(GhostProfile.name == name)):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Ghost with this name already exists")


async def _commit(db) -> None:
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Ghost with this name already exists"
        ) from exc


@router.get("", response_model=list[GhostProfileOut])
async def list_ghosts(
    db: DB,
    active: bool | None = None,
    featured: bool | None = None,
    created_by: str | None = Query(default=None, alias="createdBy"),
) -> list[GhostProfile]:
    statement = select(GhostProfile)
    if active is not None:
        statement = statement.where(GhostProfile.is_active == active)
    if featured is not None:
        statement = statement.where(GhostProfile.is_featured == featured)
    if created_by:
        statement = statement.where(GhostProfile.created_by == created_by)
    statement = statement.order_by(
        GhostProfile.is_featured.desc(), GhostProfile.updated_at.desc()
    ).limit(200)
    return list((await db.scalars(statement)).all())


@router.get("/{ghost_id}", response_model=GhostProfileOut)
async def get_ghost(ghost_id: str, db: DB) -> GhostProfile:
    return await _get(db, ghost_id)


@router.post("", status_code=status.HTTP_201_CREATED, response_model=GhostProfileOut)
async def create_ghost(body: GhostProfileIn, user: CurrentUser, db: DB) -> GhostProfile:
    await _ensure_name_free(db, body.name)
    data = body.model_dump()
    data["appearance"] = {**(body.appearance or {}), "color": body.color, "emoji": body.emoji}
    ghost = GhostProfile(**data, created_by=user.id, stats=dict(_FRESH_STATS))
    db.add(ghost)
    await _commit(db)
    return ghost


@router.put("/{ghost_id}", response_model=GhostProfileOut)
async def update_ghost(
    ghost_id: str, body: GhostProfileUpdate, user: CurrentUser, db: DB
) -> GhostProfile:
    ghost = await _get(db, ghost_id)
    _ensure_owner(ghost, user)
    changes = body.model_dump(exclude_unset=True)
    if changes.get("name") and changes["name"] != ghost.name:
        await _ensure_name_free(db, changes["name"])
    for field, value in changes.items():
        setattr(ghost, field, value)
    if "emoji" in changes or "color" in changes:
        ghost.appearance = {
            **(ghost.appearance or {}),
            **{k: changes[k] for k in ("emoji", "color") if changes.get(k)},
        }
    await _commit(db)
    return ghost


@router.delete("/{ghost_id}")
async def delete_ghost(ghost_id: str, user: CurrentUser, db: DB) -> dict:
    ghost = await _get(db, ghost_id)
    _ensure_owner(ghost, user)
    await db.delete(ghost)
    await db.commit()
    return {"success": True, "message": "Ghost profile deleted successfully"}


@router.post("/appearance")
async def update_appearance(body: AppearanceBody, user: CurrentUser, db: DB) -> dict:
    ghost = await _get(db, body.id)
    _ensure_owner(ghost, user)
    ghost.appearance = {**(ghost.appearance or {}), **body.appearance}
    await db.commit()
    return {"success": True, "appearance": ghost.appearance}


@router.post("/{ghost_id}/stats")
async def update_stats(
    ghost_id: str, body: GhostStatsBody, user: CurrentUser, db: DB
) -> dict:
    """B11: Require login and store one rating per user instead of overwriting globally."""
    ghost = await _get(db, ghost_id)
    stats = {**_FRESH_STATS, **(ghost.stats or {})}
    times = stats["timesUsed"] + 1
    stats["averageSessionLength"] = round(
        (stats["averageSessionLength"] * (times - 1) + body.session_length) / times
    )
    stats["timesUsed"] = times
    stats["lastUsed"] = utcnow().isoformat()
    if body.room_id is not None:
        stats["favoriteRooms"] = sorted({*map(str, stats["favoriteRooms"]), str(body.room_id)})
    if body.rating is not None:
        ratings = dict(stats.get("ratingsByUser") or {})
        ratings[user.id] = float(body.rating)
        stats["ratingsByUser"] = ratings
        stats["userRating"] = round(sum(ratings.values()) / len(ratings), 2)
    ghost.stats = stats
    await db.commit()
    public_stats = {k: v for k, v in stats.items() if k != "ratingsByUser"}
    return {"success": True, "stats": public_stats}


@router.post(
    "/{ghost_id}/clone", status_code=status.HTTP_201_CREATED, response_model=GhostProfileOut
)
async def clone_ghost(
    ghost_id: str, body: CloneGhostBody, user: CurrentUser, db: DB
) -> GhostProfile:
    original = await _get(db, ghost_id)
    await _ensure_name_free(db, body.name)
    copy_fields = (
        "backstory",
        "emoji",
        "color",
        "personality_traits",
        "activity_level",
        "voice_settings",
        "preferences",
        "abilities",
        "appearance",
    )
    clone = GhostProfile(
        **{f: getattr(original, f) for f in copy_fields},
        name=body.name,
        created_by=user.id,
        stats=dict(_FRESH_STATS),
        is_active=True,
        is_featured=False,
    )
    db.add(clone)
    await _commit(db)
    return clone
