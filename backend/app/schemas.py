"""Request and response models. JSON uses camelCase to match the existing frontend."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from pydantic.alias_generators import to_camel

SessionId = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.:-]+$")


class CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True)


# ---------- auth ----------


class Credentials(CamelModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginBody(CamelModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserOut(CamelModel):
    id: str
    email: str
    nickname: str | None = None
    avatar_url: str | None = None


class AuthResponse(CamelModel):
    token: str
    user: UserOut


class NicknameBody(CamelModel):
    user_id: str | None = None
    nickname: str = Field(min_length=1, max_length=80)


class AvatarBody(CamelModel):
    user_id: str | None = None
    avatar_url: str = Field(min_length=1, max_length=2_000_000)


class RitualsBody(CamelModel):
    user_id: str | None = None
    greeting: str | None = Field(default=None, max_length=500)
    goodbye: str | None = Field(default=None, max_length=500)


# ---------- chat ----------


class MessageOut(CamelModel):
    id: str
    content: str
    is_ghost: bool
    session_id: str
    personality_id: str | None = None
    mood_analysis: dict[str, Any] | None = None
    contextual_factors: dict[str, Any] | None = None
    image_url: str | None = None
    image_analysis: dict[str, Any] | None = None
    room_id: int | None = None
    created_at: datetime
    updated_at: datetime
    timestamp: datetime | None = None

    @classmethod
    def of(cls, message: Any) -> "MessageOut":
        out = cls.model_validate(message)
        out.timestamp = message.created_at
        return out


class SendMessageBody(CamelModel):
    content: str = Field(min_length=1, max_length=4000)
    session_id: str = SessionId
    personality_id: str | None = Field(default=None, max_length=64)
    image_base64: str | None = None
    language: str = Field(default="en", max_length=16)


class SendMessageResponse(CamelModel):
    messages: list[MessageOut]
    reply: str
    analysis: dict[str, Any]


class SpiritualAtmosphereBody(CamelModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class AnalyzeImageBody(CamelModel):
    image_base64: str = Field(min_length=1)
    personality_id: str | None = None
    preferences: dict[str, Any] | None = None


# ---------- stories ----------


class StartStoryBody(CamelModel):
    session_id: str = SessionId
    story_id: str = Field(max_length=64)
    user_name: str | None = Field(default=None, max_length=60)


class StoryChoiceBody(CamelModel):
    session_id: str = SessionId
    choice_id: str = Field(max_length=64)


class StoryPreferences(CamelModel):
    genre: Literal[
        "horror",
        "mystery",
        "romance",
        "adventure",
        "psychological",
        "gothic",
        "supernatural",
        "thriller",
    ]
    mood: Literal[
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
    length: Literal["short", "medium", "long"]
    user_name: str | None = Field(default=None, max_length=60)


class GenerateStoryBody(CamelModel):
    session_id: str = SessionId
    preferences: StoryPreferences


class ContinueStoryBody(CamelModel):
    session_id: str = SessionId


# ---------- games ----------


class DifficultyBody(CamelModel):
    difficulty: Literal["easy", "medium", "hard", "nightmare"] = "easy"
    include_hint: bool = False


class SpellBody(CamelModel):
    spell: str = Field(min_length=1, max_length=200)


class RoomDescriptionBody(CamelModel):
    room: str = Field(min_length=1, max_length=100)


class TranslateBody(CamelModel):
    text: str = Field(min_length=1, max_length=4000)
    target_lang: str = Field(min_length=2, max_length=40)


# ---------- ghosts ----------


class GhostProfileIn(CamelModel):
    name: str = Field(min_length=1, max_length=120)
    backstory: str = Field(default="", max_length=5000)
    emoji: str = Field(default="👻", max_length=16)
    color: str = Field(default="#8a4fff", max_length=32)
    personality_traits: list[Any] = Field(default_factory=list)
    activity_level: Literal["passive", "moderate", "active", "very_active"] = "moderate"
    voice_settings: dict[str, Any] | None = None
    preferences: dict[str, Any] | None = None
    abilities: dict[str, Any] | None = None
    appearance: dict[str, Any] | None = None
    is_active: bool = True


class GhostProfileUpdate(CamelModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    backstory: str | None = Field(default=None, max_length=5000)
    emoji: str | None = Field(default=None, max_length=16)
    color: str | None = Field(default=None, max_length=32)
    personality_traits: list[Any] | None = None
    activity_level: Literal["passive", "moderate", "active", "very_active"] | None = None
    voice_settings: dict[str, Any] | None = None
    preferences: dict[str, Any] | None = None
    abilities: dict[str, Any] | None = None
    appearance: dict[str, Any] | None = None
    is_active: bool | None = None


class GhostProfileOut(CamelModel):
    id: str
    name: str
    backstory: str
    emoji: str
    color: str | None
    personality_traits: list[Any] | None
    activity_level: str
    voice_settings: dict[str, Any] | None
    preferences: dict[str, Any] | None
    abilities: dict[str, Any] | None
    appearance: dict[str, Any] | None
    stats: dict[str, Any] | None
    created_by: str | None
    is_active: bool
    is_featured: bool
    created_at: datetime
    updated_at: datetime

    @field_validator("stats", mode="after")
    @classmethod
    def strip_private_stats(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        """B22: Never expose per-user rating maps (user IDs) in public ghost listings."""
        if not value or "ratingsByUser" not in value:
            return value
        return {k: v for k, v in value.items() if k != "ratingsByUser"}


class AppearanceBody(CamelModel):
    id: str
    appearance: dict[str, Any]


class GhostStatsBody(CamelModel):
    session_length: float = Field(default=0, ge=0)
    room_id: str | int | None = None
    rating: float | None = Field(default=None, ge=0, le=5)


class CloneGhostBody(CamelModel):
    name: str = Field(min_length=1, max_length=120)


# ---------- rooms ----------


class CreateRoomBody(CamelModel):
    name: str = Field(min_length=1, max_length=120)
    type: Literal["haunted", "group_chat"] = "haunted"
    description: str | None = Field(default=None, max_length=2000)
    privacy: Literal["public", "private", "invite_only"] = "public"
    max_participants: int = Field(default=10, ge=1, le=100)
    chat_mode: Literal["ai_focused", "friends_focused", "balanced"] | None = "balanced"
    ai_moderation_enabled: bool = True
    ai_intervention_delay: int = Field(default=30, ge=5, le=3600)
    ai_settings: dict[str, Any] | None = None
    theme: dict[str, Any] | None = None


class RoomOut(CamelModel):
    id: int
    name: str
    type: str
    description: str | None
    privacy: str
    max_participants: int
    participant_count: int = 0
    chat_mode: str | None
    theme: dict[str, Any] | None
    decorations: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime


class RoomDetailOut(RoomOut):
    invite_code: str | None = None
    ai_moderation_enabled: bool
    ai_intervention_delay: int
    ai_settings: dict[str, Any] | None
    conversation_metrics: dict[str, Any] | None
    owner_id: str | None


class JoinRoomBody(CamelModel):
    room_id: int
    user_id: str | int | None = None


class JoinInviteBody(CamelModel):
    invite_code: str = Field(min_length=4, max_length=16)
    user_id: str | int | None = None


class DecorateBody(CamelModel):
    room_id: int
    decorations: dict[str, Any]


# ---------- session progress ----------


class ProgressOut(CamelModel):
    session_id: str
    user_id: str | None
    energy: int
    achievements: list[Any]
    rooms_visited: list[Any]
    meta: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class ProgressPut(CamelModel):
    energy: int | None = None
    achievements: list[dict[str, Any]] | None = None
    rooms_visited: list[str] | None = None
    meta: dict[str, Any] | None = None


class ProgressPatch(CamelModel):
    energy: int | None = None
    add_achievements: list[dict[str, Any]] | None = None
    add_rooms: list[str] | None = None
    meta: dict[str, Any] | None = None


# ---------- AI memory ----------


class StoreMemoryBody(CamelModel):
    user_id: str | None = None
    content: str = Field(min_length=1, max_length=4000)
    type: Literal[
        "preference", "conversation", "emotion", "behavior", "relationship", "achievement"
    ] = "conversation"
    context: str | None = Field(default=None, max_length=4000)


class AnalyzeSentimentBody(CamelModel):
    user_id: str | None = None
    message_id: str = Field(min_length=1, max_length=64)
    content: str = Field(min_length=1, max_length=4000)


class InteractionData(CamelModel):
    sentiment: float = Field(default=0, ge=-1, le=1)
    topics: list[str] = Field(default_factory=list)
    duration: int = Field(default=0, ge=0, le=86_400)
    intimacy_change: float | None = Field(default=None, ge=-10, le=10)
    trust_change: float | None = Field(default=None, ge=-10, le=10)
    fear_change: float | None = Field(default=None, ge=-10, le=10)


class UpdateRelationshipBody(CamelModel):
    user_id: str | None = None
    ghost_personality_id: str = Field(min_length=1, max_length=64)
    interaction_data: InteractionData


class AIContextBody(CamelModel):
    user_id: str | None = None
    ghost_personality_id: str = Field(min_length=1, max_length=64)
    current_message: str = Field(min_length=1, max_length=4000)
