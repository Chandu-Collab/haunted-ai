from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import DB, CurrentUser, SettingsDep, ensure_self
from app.core.security import create_access_token, hash_password, verify_password
from app.models import User
from app.schemas import (
    AuthResponse,
    AvatarBody,
    Credentials,
    LoginBody,
    NicknameBody,
    RitualsBody,
    UserOut,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _auth_response(user: User, settings) -> AuthResponse:
    token = create_access_token(user.id, settings.jwt_secret, settings.jwt_expires_days)
    return AuthResponse(token=token, user=UserOut.model_validate(user))


@router.post("/signup", status_code=status.HTTP_201_CREATED, response_model=AuthResponse)
async def signup(body: Credentials, db: DB, settings: SettingsDep) -> AuthResponse:
    email = body.email.lower()
    if await db.scalar(select(User).where(func.lower(User.email) == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "User already exists")
    user = User(email=email, password_hash=hash_password(body.password))
    db.add(user)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "User already exists") from exc
    return _auth_response(user, settings)


@router.post("/login", response_model=AuthResponse)
async def login(body: LoginBody, db: DB, settings: SettingsDep) -> AuthResponse:
    user = await db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid credentials")
    return _auth_response(user, settings)


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)


@router.post("/nickname")
async def update_nickname(body: NicknameBody, user: CurrentUser, db: DB) -> dict:
    ensure_self(user, body.user_id)
    user.nickname = body.nickname.strip()
    await db.commit()
    return {"success": True, "nickname": user.nickname}


@router.post("/avatar")
async def update_avatar(body: AvatarBody, user: CurrentUser, db: DB) -> dict:
    ensure_self(user, body.user_id)
    user.avatar_url = body.avatar_url
    await db.commit()
    return {"success": True, "avatarUrl": user.avatar_url}


@router.get("/rituals")
async def get_rituals(
    user: CurrentUser, user_id: str | None = Query(default=None, alias="userId")
) -> dict:
    ensure_self(user, user_id)
    return {"greeting": user.greeting, "goodbye": user.goodbye}


@router.post("/rituals")
async def update_rituals(body: RitualsBody, user: CurrentUser, db: DB) -> dict:
    ensure_self(user, body.user_id)
    if body.greeting is not None:
        user.greeting = body.greeting
    if body.goodbye is not None:
        user.goodbye = body.goodbye
    await db.commit()
    return {"success": True, "greeting": user.greeting, "goodbye": user.goodbye}


@router.post("/logout")
async def logout(user: CurrentUser) -> dict:
    """G5: Explicit sign-out endpoint.

    Note: Current JWTs are stateless; add a Redis/DB denylist + refresh token rotation
    and email provider (SMTP/Resend) for full revocation, password reset, and verification.
    """
    return {"success": True, "userId": user.id}
