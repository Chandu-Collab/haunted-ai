"""Shared FastAPI dependencies: database session, current user, services."""

from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models import User
from app.services.ai import AIProvider
from app.services.ai_memory import AIMemoryService
from app.services.chat import ChatService
from app.services.games import GamesService
from app.services.weather import WeatherService

_bearer = HTTPBearer(auto_error=False)


def get_app_settings(request: Request) -> Settings:
    """The settings this app instance was created with (not a fresh read of the env)."""
    return request.app.state.settings


DB = Annotated[AsyncSession, Depends(get_db)]
SettingsDep = Annotated[Settings, Depends(get_app_settings)]


async def optional_user(
    db: DB,
    settings: SettingsDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User | None:
    """The logged-in user, or None for visitors. An invalid token is an error, not a visitor."""
    if credentials is None:
        return None
    user_id = decode_access_token(credentials.credentials, settings.jwt_secret)
    user = await db.get(User, user_id) if user_id else None
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")
    return user


async def current_user(user: Annotated[User | None, Depends(optional_user)]) -> User:
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Login required")
    return user


OptionalUser = Annotated[User | None, Depends(optional_user)]
CurrentUser = Annotated[User, Depends(current_user)]


def ensure_self(user: User, claimed_user_id: str | None) -> None:
    """The frontend still sends `userId`; it must match the token's user."""
    if claimed_user_id is not None and str(claimed_user_id) != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can only act on your own account")


def _state(request: Request, name: str):
    return getattr(request.app.state, name)


def get_ai(request: Request) -> AIProvider:
    return _state(request, "ai")


def get_chat_service(request: Request) -> ChatService:
    return _state(request, "chat_service")


def get_games_service(request: Request) -> GamesService:
    return _state(request, "games_service")


def get_memory_service(request: Request) -> AIMemoryService:
    return _state(request, "memory_service")


def get_weather_service(request: Request) -> WeatherService:
    return _state(request, "weather_service")


AI = Annotated[AIProvider, Depends(get_ai)]
Chat = Annotated[ChatService, Depends(get_chat_service)]
Games = Annotated[GamesService, Depends(get_games_service)]
MemoryServiceDep = Annotated[AIMemoryService, Depends(get_memory_service)]
Weather = Annotated[WeatherService, Depends(get_weather_service)]
