"""The ghost chat flow: build the prompt, ask the AI, save both sides of the conversation."""

import base64
import binascii
import logging
import random
import re
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utcnow
from app.models import ChatMessage
from app.services import content, safety, sentiment, session_memory, stories
from app.services.ai import AIError, AIProvider, GenerationOptions, ImageInput, Turn
from app.services.weather import WeatherService, weather_prompt

logger = logging.getLogger(__name__)

HISTORY_TURNS = 12
_MAX_TOKENS = {"brief": 1024, "moderate": 1536, "elaborate": 2048}
_LENGTH_GUIDE = {
    "brief": "Keep replies short: one to three sentences.",
    "moderate": "Keep replies to a short paragraph.",
    "elaborate": "Replies may be one or two rich paragraphs.",
}
_DATA_URL = re.compile(r"^data:(image/[a-zA-Z0-9.+-]+);base64,")


class InvalidImage(ValueError):
    pass


def decode_image(image_base64: str, max_chars: int) -> ImageInput:
    if len(image_base64) > max_chars:
        raise InvalidImage("Image is too large")
    mime = "image/jpeg"
    if match := _DATA_URL.match(image_base64):
        mime = match.group(1)
        image_base64 = image_base64[match.end() :]
    try:
        data = base64.b64decode(image_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise InvalidImage("Image is not valid base64") from exc
    return ImageInput(data=data, mime_type=mime)


def build_system_prompt(
    personality: dict[str, Any],
    *,
    mood: dict[str, Any],
    memory_text: str,
    weather_text: str,
    story_text: str,
    language: str,
    risk: str | None,
) -> str:
    style = personality.get("responseStyle", {})
    sections = [
        personality["systemPrompt"],
        "How to speak:\n"
        f"- Tone: {style.get('tone', 'warm')}; vocabulary: {style.get('vocabulary', 'natural')}.\n"
        f"- {_LENGTH_GUIDE.get(style.get('lengthPreference', 'moderate'), '')}\n"
        "- Stay in character, and actually respond to what the visitor said.\n"
        "- Vary your openings; do not start every reply with the same phrase.",
        f"Your backstory: {personality.get('backstory', '')}",
        f"What you remember about this visitor:\n{memory_text}",
    ]
    mood_hint = personality.get("moodResponses", {}).get(mood.get("dominant", ""))
    if mood_hint:
        sections.append(f"The visitor seems to feel {mood['dominant']}. {mood_hint}")
    if weather_text:
        sections.append(f"The atmosphere right now (use lightly, if at all):\n{weather_text}")
    if story_text:
        sections.append(story_text)
    if language and language != "en":
        sections.append(
            f"Reply only in the language with code '{language}', keeping your personality."
        )
    sections.append(safety.AI_DISCLOSURE)
    if risk:
        sections.append(safety.CRISIS_GUIDANCE)
    return "\n\n".join(s for s in sections if s)


def history_to_turns(messages: Sequence[ChatMessage]) -> list[Turn]:
    """Real chat turns for the model, merging consecutive messages from the same side."""
    turns: list[Turn] = []
    for message in messages:
        role = "model" if message.is_ghost else "user"
        if turns and turns[-1].role == role:
            turns[-1] = Turn(role=role, text=f"{turns[-1].text}\n{message.content}")
        else:
            turns.append(Turn(role=role, text=message.content))
    while turns and turns[0].role == "model":
        turns.pop(0)
    return turns


def fallback_reply(personality: dict[str, Any]) -> str:
    return random.choice(personality.get("fallbackLines") or ["...the ghost is silent..."])


@dataclass
class PreparedReply:
    personality: dict[str, Any]
    system: str
    turns: list[Turn]
    options: GenerationOptions
    user_message: ChatMessage
    mood: dict[str, Any]
    context: dict[str, Any]
    risk: str | None
    topics: list[str] = field(default_factory=list)


class ChatService:
    def __init__(self, ai: AIProvider, weather: WeatherService) -> None:
        self.ai = ai
        self.weather = weather

    async def recent_messages(self, db: AsyncSession, session_id: str, limit: int) -> list:
        rows = await db.scalars(
            select(ChatMessage)
            .where(ChatMessage.session_id == session_id)
            .order_by(ChatMessage.created_at.desc(), ChatMessage.is_ghost.desc())
            .limit(limit)
        )
        return list(reversed(rows.all()))

    async def prepare(
        self,
        db: AsyncSession,
        *,
        session_id: str,
        content_text: str,
        personality_id: str | None,
        language: str,
        image: ImageInput | None,
        user_id: str | None,
    ) -> PreparedReply:
        personality = content.get_personality(personality_id)
        mood = sentiment.analyze_mood(content_text)
        risk = safety.detect_risk(content_text)

        history = await self.recent_messages(db, session_id, HISTORY_TURNS)
        context = sentiment.contextual_factors(conversation_length=len(history) + 1)

        user_message = ChatMessage(
            created_at=utcnow(),
            session_id=session_id,
            user_id=user_id,
            content=content_text,
            is_ghost=False,
            personality_id=personality["id"],
            mood_analysis=mood,
            contextual_factors=context,
            image_analysis={"attached": True, "mimeType": image.mime_type} if image else None,
        )
        db.add(user_message)

        memory_record = await session_memory.load(db, session_id)
        memory_record.profile = session_memory.learn_from_message(
            memory_record.profile, content_text, mood
        )

        weather_data = None
        if personality.get("weatherSensitivity", 0) > 0.5:
            weather_data = await self.weather.current()
            context["weather"] = {
                k: weather_data[k] for k in ("condition", "temperature", "description")
            }

        story_text = await stories.chat_context(db, session_id)
        system = build_system_prompt(
            personality,
            mood=mood,
            memory_text=session_memory.memory_prompt(memory_record.profile, personality["id"]),
            weather_text=weather_prompt(weather_data),
            story_text=story_text,
            language=language,
            risk=risk,
        )
        turns = history_to_turns(history)
        turns.append(Turn(role="user", text=content_text, images=(image,) if image else ()))
        length = personality.get("responseStyle", {}).get("lengthPreference", "moderate")
        options = GenerationOptions(
            temperature=0.9, max_output_tokens=_MAX_TOKENS.get(length, 1536)
        )
        return PreparedReply(
            personality=personality,
            system=system,
            turns=turns,
            options=options,
            user_message=user_message,
            mood=mood,
            context=context,
            risk=risk,
            topics=mood.get("topics", []),
        )

    async def generate(self, prepared: PreparedReply) -> str:
        try:
            return await self.ai.generate(
                prepared.turns, system=prepared.system, options=prepared.options
            )
        except AIError:
            return fallback_reply(prepared.personality)

    async def stream(self, prepared: PreparedReply) -> AsyncIterator[str]:
        produced = False
        try:
            async for piece in self.ai.stream(
                prepared.turns, system=prepared.system, options=prepared.options
            ):
                produced = True
                yield piece
        except AIError:
            if not produced:
                yield fallback_reply(prepared.personality)

    async def finish(
        self, db: AsyncSession, prepared: PreparedReply, reply_text: str
    ) -> ChatMessage:
        ghost_message = ChatMessage(
            created_at=utcnow(),
            session_id=prepared.user_message.session_id,
            user_id=prepared.user_message.user_id,
            content=reply_text.strip() or fallback_reply(prepared.personality),
            is_ghost=True,
            personality_id=prepared.personality["id"],
            mood_analysis=prepared.mood,
            contextual_factors=prepared.context,
        )
        db.add(ghost_message)
        memory_record = await session_memory.load(db, prepared.user_message.session_id)
        memory_record.profile = session_memory.record_exchange(
            memory_record.profile, prepared.personality["id"], prepared.topics
        )
        await db.commit()
        return ghost_message

    def analysis(self, prepared: PreparedReply) -> dict[str, Any]:
        return {
            "userMood": prepared.mood,
            "ghostMood": prepared.mood,
            "context": prepared.context,
            "personality": prepared.personality["id"],
            "safety": {"flag": prepared.risk} if prepared.risk else None,
        }
