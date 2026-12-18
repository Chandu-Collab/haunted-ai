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
from app.models import ChatMessage, GhostProfile, Memory, Relationship, SentimentRecord
from app.services import ai_memory, content, safety, sentiment, session_memory, stories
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


def _custom_personality_from_profile(ghost: GhostProfile) -> dict[str, Any]:
    """Build a chat personality dict from a user-created GhostProfile row."""
    traits = [str(t) for t in (ghost.personality_traits or []) if t]
    trait_text = ", ".join(traits) if traits else "mysterious and atmospheric"
    voice = ghost.voice_settings or {}
    backstory = ghost.backstory.strip() if ghost.backstory else ""
    return {
        "id": ghost.id,
        "name": ghost.name,
        "emoji": ghost.emoji or "👻",
        "color": ghost.color or "#8a4fff",
        "description": backstory[:240],
        "backstory": backstory,
        "systemPrompt": (
            f"You are {ghost.name}, a custom haunted spirit. "
            f"Your personality traits are: {trait_text}. "
            f"Your activity level is {ghost.activity_level}. "
            + (f"Your backstory: {backstory}" if backstory else "")
        ).strip(),
        "responseStyle": {
            "tone": traits[0] if traits else "mysterious",
            "vocabulary": "evocative",
            "lengthPreference": "moderate",
        },
        "voiceSettings": {
            "rate": voice.get("rate", 1.0),
            "pitch": voice.get("pitch", 1.0),
            "volume": voice.get("volume", 1.0),
            "gender": voice.get("gender", "neutral"),
        },
        "weatherSensitivity": 0.6,
        "moodResponses": {},
        "fallbackLines": [f"*{ghost.name} fades momentarily into the mist...*"],
    }


def _long_term_memory_prompt(
    memories: Sequence[Memory], relationship: Relationship | None
) -> str:
    lines: list[str] = []
    if relationship is not None:
        lines.append(
            f"Relationship status: {relationship.status} "
            f"(trust {relationship.trust_level:.0f}, intimacy {relationship.intimacy_level:.0f}, "
            f"affection {relationship.affection_level:.0f}, "
            f"conversations {relationship.conversation_count})."
        )
    if memories:
        lines.append("Long-term memories about this visitor:")
        for m in memories:
            lines.append(f"- ({m.memory_type}, {ai_memory.memory_age(m.created_at)}) {m.content}")
    return "\n".join(lines)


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
    user_text: str = ""


class ChatService:
    def __init__(
        self,
        ai: AIProvider,
        weather: WeatherService,
        *,
        history_turns: int = HISTORY_TURNS,
    ) -> None:
        self.ai = ai
        self.weather = weather
        self.history_turns = history_turns

    async def resolve_personality(
        self, db: AsyncSession, personality_id: str | None
    ) -> dict[str, Any]:
        """Return a built-in personality, or look up a custom GhostProfile by UUID."""
        if personality_id and not content.has_personality(personality_id):
            ghost = await db.get(GhostProfile, personality_id)
            if ghost is not None:
                return _custom_personality_from_profile(ghost)
        return content.get_personality(personality_id)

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
        personality = await self.resolve_personality(db, personality_id)
        mood = sentiment.analyze_mood(content_text)
        risk = safety.detect_risk(content_text)

        history = await self.recent_messages(db, session_id, self.history_turns)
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

        # D2 & G1: Signed-in users get long-term memories and relationship status in the prompt;
        # guests use session memory only.
        memory_sections = [session_memory.memory_prompt(memory_record.profile, personality["id"])]
        if user_id:
            lt_memories = (
                await db.scalars(
                    select(Memory)
                    .where(Memory.user_id == user_id)
                    .order_by(Memory.importance.desc(), Memory.created_at.desc())
                    .limit(5)
                )
            ).all()
            relationship = await db.scalar(
                select(Relationship).where(
                    Relationship.user_id == user_id,
                    Relationship.ghost_personality_id == personality["id"],
                )
            )
            lt_text = _long_term_memory_prompt(lt_memories, relationship)
            if lt_text:
                memory_sections.append(lt_text)
        memory_text = "\n\n".join(s for s in memory_sections if s)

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
            memory_text=memory_text,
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
            user_text=content_text,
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

        # B6 & D1: Record sentiment once (from prepared.mood, no second Gemini call),
        # update relationship, and store noteworthy long-term memory for signed-in users.
        user_id = prepared.user_message.user_id
        if user_id and prepared.user_text:
            mood = prepared.mood
            overall = float(mood.get("overallSentiment") or 0.0)
            emotions = mood.get("emotions") or {}
            db.add(
                SentimentRecord(
                    user_id=user_id,
                    message_id=prepared.user_message.id,
                    content=prepared.user_text,
                    overall_sentiment=overall,
                    emotions={
                        k: float(emotions.get(k, 0.0))
                        for k in ("joy", "sadness", "anger", "fear", "surprise", "disgust")
                    },
                    stress_level=float(emotions.get("fear", 0.0)),
                    engagement_level=0.5,
                    topics=prepared.topics or ["general"],
                    contextual_factors={
                        "timeOfDay": prepared.context.get("timeOfDay", sentiment.time_of_day()),
                        "source": "keywords",
                    },
                )
            )
            if len(prepared.user_text) >= 15:
                db.add(
                    Memory(
                        user_id=user_id,
                        content=prepared.user_text,
                        memory_type="conversation",
                        context=prepared.personality["id"],
                        importance=ai_memory.importance(prepared.user_text, "conversation"),
                        emotional_weight=ai_memory.emotional_weight(prepared.user_text),
                        tags=ai_memory.tags_for(prepared.user_text),
                    )
                )
            rel = await db.scalar(
                select(Relationship).where(
                    Relationship.user_id == user_id,
                    Relationship.ghost_personality_id == prepared.personality["id"],
                )
            )
            if rel is None:
                rel = Relationship(
                    user_id=user_id,
                    ghost_personality_id=prepared.personality["id"],
                    trust_level=0.0,
                    intimacy_level=0.0,
                    fear_level=10.0,
                    affection_level=0.0,
                    conversation_count=0,
                    total_interaction_time=0,
                    milestones=[],
                    status="stranger",
                )
                db.add(rel)
            prev_status = rel.status
            rel.conversation_count += 1
            rel.total_interaction_time += 30
            rel.last_interaction = utcnow()
            strength = abs(overall)
            trust_delta = 0.5 if overall > 0 else -0.2
            intimacy_delta = 0.3 if len(prepared.user_text) > 50 else 0.1
            fear_delta = 0.3 if overall < -0.5 else -0.1
            rel.trust_level += trust_delta * strength
            rel.intimacy_level += intimacy_delta * strength
            rel.fear_level += fear_delta
            if overall > 0.3:
                rel.affection_level += 0.5
                rel.trust_level += 0.2
                rel.intimacy_level += 0.3
                rel.fear_level -= 0.1
            elif overall < -0.3:
                rel.trust_level -= 0.3
                rel.fear_level += 0.5
                rel.affection_level -= 0.2
            rel.trust_level = max(-100.0, min(100.0, rel.trust_level))
            rel.intimacy_level = max(0.0, min(100.0, rel.intimacy_level))
            rel.fear_level = max(0.0, min(100.0, rel.fear_level))
            rel.affection_level = max(0.0, min(100.0, rel.affection_level))
            rel.status = ai_memory.relationship_status(rel)
            if rel.status != prev_status:
                rel.milestones = [
                    *(rel.milestones or []),
                    {"status": rel.status, "at": rel.last_interaction.isoformat()},
                ]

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
