"""Long-term memory, relationships and sentiment history for logged-in users."""

import math
import re
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Memory, Relationship, SentimentRecord
from app.services import sentiment
from app.services.ai import AIError, AIProvider, GenerationOptions, single

MAX_MEMORIES_PER_USER = 1000
_TYPE_IMPORTANCE = {"preference": 7, "emotion": 6, "relationship": 8, "achievement": 7}
_EMOTIONAL_WORDS = [
    "love",
    "hate",
    "fear",
    "terrified",
    "excited",
    "depressed",
    "angry",
    "furious",
    "ecstatic",
    "devastated",
    "anxious",
    "overwhelmed",
]
_TAG_WORDS = {
    "personal": ["i", "me", "my", "myself"],
    "work": ["work", "job", "office", "career", "boss", "colleague"],
    "family": ["family", "mother", "father", "sister", "brother", "parent"],
    "hobby": ["hobby", "play", "paint", "music", "game"],
    "fear": ["fear", "scared", "afraid", "terrified", "nervous"],
    "dream": ["dream", "wish"],
    "goal": ["goal", "plan", "want to"],
    "relationship": ["friend", "partner", "boyfriend", "girlfriend"],
    "secret": ["secret"],
}
_WORD = re.compile(r"[a-z']+")


class SentimentResult(BaseModel):
    overallSentiment: float = Field(ge=-1, le=1)
    joy: float = Field(ge=0, le=1)
    sadness: float = Field(ge=0, le=1)
    anger: float = Field(ge=0, le=1)
    fear: float = Field(ge=0, le=1)
    surprise: float = Field(ge=0, le=1)
    disgust: float = Field(ge=0, le=1)
    stressLevel: float = Field(ge=0, le=1)
    engagementLevel: float = Field(ge=0, le=1)
    topics: list[str]
    conversationalTone: str
    emotionalState: str


def importance(text: str, memory_type: str) -> float:
    words = _WORD.findall(text.lower())
    score = _TYPE_IMPORTANCE.get(memory_type, 5)
    score += 0.5 * sum(w in ("i", "me", "my", "mine", "myself") for w in words)
    score += 0.8 * sum(w in _EMOTIONAL_WORDS for w in set(words))
    score += 1 if len(text) > 100 else 0
    return max(1.0, min(10.0, score))


def emotional_weight(text: str) -> float:
    lower = text.lower()
    return min(5.0, 1.0 + 0.5 * sum(word in lower for word in _EMOTIONAL_WORDS))


def tags_for(text: str) -> list[str]:
    words = set(_WORD.findall(text.lower()))
    lower = text.lower()
    found = [
        tag
        for tag, cues in _TAG_WORDS.items()
        if any((c in words) if " " not in c else (c in lower) for c in cues)
    ]
    return found or ["general"]


def cosine(a: list[float] | None, b: list[float] | None) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


def word_overlap(a: str, b: str) -> float:
    left, right = set(_WORD.findall(a.lower())), set(_WORD.findall(b.lower()))
    return len(left & right) / len(left | right) if left and right else 0.0


def relationship_status(r: Relationship) -> str:
    if r.trust_level < -50 or r.fear_level > 80:
        return "enemy"
    if r.trust_level < -20 or r.fear_level > 60:
        return "rival"
    if r.intimacy_level > 80 and r.affection_level > 70 and r.trust_level > 60:
        return "soulmate"
    if r.intimacy_level > 60 and r.affection_level > 50 and r.trust_level > 40:
        return "confidant"
    if r.intimacy_level > 40 and r.affection_level > 30 and r.trust_level > 20:
        return "close_friend"
    if r.intimacy_level > 20 and r.affection_level > 15 and r.trust_level > 0:
        return "friend"
    if r.conversation_count > 5 or r.intimacy_level > 5:
        return "acquaintance"
    return "stranger"


def apply_relationship_interaction(
    r: Relationship, data: dict[str, Any], *, now: datetime | None = None
) -> None:
    """Apply one interaction's scoring to a Relationship row (D9: single source of truth)."""
    previous_status = r.status
    r.conversation_count += 1
    r.total_interaction_time += int(data.get("duration") or 0)
    r.last_interaction = now or datetime.now(UTC)

    mood = float(data.get("sentiment") or 0.0)
    strength = abs(mood)
    r.trust_level += float(data.get("trustChange") or 0) * strength
    r.intimacy_level += float(data.get("intimacyChange") or 0) * strength
    r.fear_level += float(data.get("fearChange") or 0)
    if mood > 0.3:
        r.affection_level += 0.5
        r.trust_level += 0.2
        r.intimacy_level += 0.3
        r.fear_level -= 0.1
    elif mood < -0.3:
        r.trust_level -= 0.3
        r.fear_level += 0.5
        r.affection_level -= 0.2

    r.trust_level = max(-100.0, min(100.0, r.trust_level))
    r.intimacy_level = max(0.0, min(100.0, r.intimacy_level))
    r.fear_level = max(0.0, min(100.0, r.fear_level))
    r.affection_level = max(0.0, min(100.0, r.affection_level))
    r.status = relationship_status(r)
    if r.status != previous_status:
        r.milestones = [
            *(r.milestones or []),
            {"status": r.status, "at": r.last_interaction.isoformat()},
        ]


def memory_age(created_at: datetime) -> str:
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=UTC)
    days = (datetime.now(UTC) - created_at).days
    if days <= 0:
        return "today"
    if days == 1:
        return "yesterday"
    if days < 7:
        return f"{days} days ago"
    if days < 30:
        return f"{days // 7} weeks ago"
    return f"{days // 30} months ago"


def relationship_view(r: Relationship | None) -> dict[str, Any]:
    if r is None:
        return {
            "status": "stranger",
            "trust": 0,
            "intimacy": 0,
            "fear": 10,
            "affection": 0,
            "conversationCount": 0,
            "totalInteractionTime": 0,
            "lastInteraction": None,
            "milestones": [],
            "isNew": True,
        }
    return {
        "status": r.status,
        "trust": r.trust_level,
        "intimacy": r.intimacy_level,
        "fear": r.fear_level,
        "affection": r.affection_level,
        "conversationCount": r.conversation_count,
        "totalInteractionTime": r.total_interaction_time,
        "lastInteraction": r.last_interaction,
        "milestones": r.milestones or [],
        "isNew": False,
    }


class AIMemoryService:
    def __init__(self, ai: AIProvider) -> None:
        self.ai = ai

    async def _embed(self, text: str) -> list[float] | None:
        try:
            return await self.ai.embed(text)
        except AIError:
            return None

    async def store(
        self, db: AsyncSession, user_id: str, text: str, memory_type: str, context: str | None
    ) -> Memory:
        memory = Memory(
            user_id=user_id,
            content=text,
            memory_type=memory_type,
            context=context,
            importance=importance(text, memory_type),
            emotional_weight=emotional_weight(text),
            tags=tags_for(text),
            embedding=await self._embed(text),
        )
        db.add(memory)
        await db.flush()
        await self._trim(db, user_id)
        await db.commit()
        return memory

    async def _trim(self, db: AsyncSession, user_id: str) -> None:
        count = await db.scalar(select(func.count()).where(Memory.user_id == user_id))
        if count and count > MAX_MEMORIES_PER_USER:
            oldest_unimportant = (
                select(Memory.id)
                .where(Memory.user_id == user_id, Memory.importance < 3)
                .order_by(Memory.created_at)
                .limit(count - MAX_MEMORIES_PER_USER)
            )
            await db.execute(delete(Memory).where(Memory.id.in_(oldest_unimportant)))

    async def relevant(
        self, db: AsyncSession, user_id: str, query: str, limit: int
    ) -> list[Memory]:
        rows = (
            await db.scalars(
                select(Memory)
                .where(Memory.user_id == user_id)
                .order_by(Memory.importance.desc(), Memory.created_at.desc())
                .limit(300)
            )
        ).all()
        if not query:
            chosen = list(rows[:limit])
        else:
            query_vector = await self._embed(query)

            def score(m: Memory) -> float:
                similarity = (
                    cosine(query_vector, m.embedding)
                    if query_vector and m.embedding
                    else word_overlap(query, m.content)
                )
                return similarity * (0.5 + m.importance / 10)

            chosen = sorted(rows, key=score, reverse=True)[:limit]
        now = datetime.now(UTC)
        for memory in chosen:
            memory.access_count += 1
            memory.last_accessed = now
        await db.commit()
        return chosen

    async def analyze_sentiment(
        self, db: AsyncSession, user_id: str, message_id: str, text: str
    ) -> SentimentRecord:
        try:
            result = await self.ai.generate_json(
                single(
                    "Analyse the emotional content of the message between the markers. "
                    f"Scores are 0 to 1, overall sentiment -1 to 1.\n<<<\n{text}\n>>>"
                ),
                SentimentResult,
                options=GenerationOptions(temperature=0.2, max_output_tokens=1024),
            )
            emotions = {
                k: getattr(result, k)
                for k in ("joy", "sadness", "anger", "fear", "surprise", "disgust")
            }
            record = SentimentRecord(
                overall_sentiment=result.overallSentiment,
                emotions=emotions,
                stress_level=result.stressLevel,
                engagement_level=result.engagementLevel,
                topics=result.topics,
                contextual_factors={
                    "conversationalTone": result.conversationalTone,
                    "emotionalState": result.emotionalState,
                    "timeOfDay": sentiment.time_of_day(),
                },
            )
        except AIError:
            mood = sentiment.analyze_mood(text)
            record = SentimentRecord(
                overall_sentiment=mood["overallSentiment"],
                emotions={
                    k: mood["emotions"].get(k, 0.0)
                    for k in ("joy", "sadness", "anger", "fear", "surprise", "disgust")
                },
                stress_level=mood["emotions"].get("fear", 0.0),
                engagement_level=0.5,
                topics=mood["topics"] or ["general"],
                contextual_factors={"timeOfDay": sentiment.time_of_day(), "source": "keywords"},
            )
        record.user_id, record.message_id, record.content = user_id, message_id, text
        db.add(record)
        await db.commit()
        return record

    async def relationship(
        self, db: AsyncSession, user_id: str, ghost_id: str
    ) -> Relationship | None:
        return await db.scalar(
            select(Relationship).where(
                Relationship.user_id == user_id, Relationship.ghost_personality_id == ghost_id
            )
        )

    async def update_relationship(
        self, db: AsyncSession, user_id: str, ghost_id: str, data: dict[str, Any]
    ) -> Relationship:
        r = await self.relationship(db, user_id, ghost_id)
        if r is None:
            r = Relationship(
                user_id=user_id,
                ghost_personality_id=ghost_id,
                trust_level=0.0,
                intimacy_level=0.0,
                fear_level=10.0,
                affection_level=0.0,
                conversation_count=0,
                total_interaction_time=0,
                milestones=[],
                status="stranger",
            )
            db.add(r)
        apply_relationship_interaction(r, data)
        await db.commit()
        return r

    async def sentiment_trend(
        self, db: AsyncSession, user_id: str, limit: int
    ) -> dict[str, Any] | None:
        recent = (
            await db.scalars(
                select(SentimentRecord)
                .where(SentimentRecord.user_id == user_id)
                .order_by(SentimentRecord.created_at.desc())
                .limit(limit)
            )
        ).all()
        if not recent:
            return None
        values = [s.overall_sentiment for s in recent]
        half = len(values) // 2
        trend = "stable"
        if half:
            newer, older = values[:half], values[half:]
            difference = sum(newer) / len(newer) - sum(older) / len(older)
            trend = (
                "improving" if difference > 0.1 else "declining" if difference < -0.1 else "stable"
            )
        return {
            "averageSentiment": sum(values) / len(values),
            "averageEngagement": sum(s.engagement_level for s in recent) / len(recent),
            "averageStress": sum(s.stress_level for s in recent) / len(recent),
            "trend": trend,
            "recentCount": len(recent),
        }

    async def context(
        self, db: AsyncSession, user_id: str, ghost_id: str, message: str
    ) -> dict[str, Any]:
        memories = await self.relevant(db, user_id, message, 5)
        r = await self.relationship(db, user_id, ghost_id)
        trend = await self.sentiment_trend(db, user_id, 20)
        tag_counts: dict[str, int] = {}
        for m in await self.relevant(db, user_id, "", 20):
            for tag in m.tags or []:
                tag_counts[tag] = tag_counts.get(tag, 0) + 1

        style, intensity, length = "mysterious", 0.5, "medium"
        if r is not None:
            style = (
                "intimate"
                if r.intimacy_level > 60
                else "friendly"
                if r.trust_level > 40
                else "menacing"
                if r.fear_level > 60
                else "caring"
                if r.affection_level > 30
                else "neutral"
            )
            intensity = min(
                1.0, 0.5 + r.intimacy_level / 200 + r.affection_level / 200 + r.fear_level / 400
            )
            engagement = (trend or {}).get("averageEngagement", 0.5)
            if r.intimacy_level > 50 and engagement > 0.6:
                length = "long"
            elif r.fear_level > 60 or engagement < 0.3:
                length = "short"

        view = relationship_view(r)
        return {
            "memories": [
                {
                    "content": m.content,
                    "type": m.memory_type,
                    "importance": m.importance,
                    "age": memory_age(m.created_at),
                }
                for m in memories
            ],
            "relationship": {
                k: view[k]
                for k in (
                    "status",
                    "trust",
                    "intimacy",
                    "fear",
                    "affection",
                    "conversationCount",
                    "lastInteraction",
                )
            },
            "sentimentTrend": trend,
            "personalityAdaptation": {
                "communicationStyle": style,
                "emotionalIntensity": intensity,
                "topicPreferences": [
                    t for t, _ in sorted(tag_counts.items(), key=lambda kv: -kv[1])
                ][:5],
                "responseLength": length,
            },
        }
