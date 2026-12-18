"""Long-term memory for logged-in users. Every route acts only on the caller's own data."""

from fastapi import APIRouter, Query, status

from app.api.deps import DB, CurrentUser, MemoryServiceDep, ensure_self
from app.core.rate_limit import limit
from app.schemas import (
    AIContextBody,
    AnalyzeSentimentBody,
    StoreMemoryBody,
    UpdateRelationshipBody,
)
from app.services.ai_memory import relationship_view

router = APIRouter(prefix="/api/ai-memory", tags=["ai-memory"])


@router.post("/memory", status_code=status.HTTP_201_CREATED, dependencies=[limit("ai")])
async def store_memory(
    body: StoreMemoryBody, user: CurrentUser, db: DB, service: MemoryServiceDep
) -> dict:
    ensure_self(user, body.user_id)
    memory = await service.store(db, user.id, body.content, body.type, body.context)
    return {
        "success": True,
        "memory": {
            "id": memory.id,
            "type": memory.memory_type,
            "importance": memory.importance,
            "createdAt": memory.created_at,
        },
    }


@router.get("/memory/{user_id}")
async def get_memories(
    user_id: str,
    user: CurrentUser,
    db: DB,
    service: MemoryServiceDep,
    query: str = Query(default="", max_length=500),
    limit_: int = Query(default=5, ge=1, le=50, alias="limit"),
) -> dict:
    ensure_self(user, user_id)
    memories = await service.relevant(db, user.id, query, limit_)
    return {
        "success": True,
        "memories": [
            {
                "id": m.id,
                "content": m.content,
                "type": m.memory_type,
                "importance": m.importance,
                "tags": m.tags or [],
                "createdAt": m.created_at,
                "accessCount": m.access_count,
            }
            for m in memories
        ],
    }


@router.post("/sentiment/analyze", dependencies=[limit("ai")])
async def analyze_sentiment(
    body: AnalyzeSentimentBody, user: CurrentUser, db: DB, service: MemoryServiceDep
) -> dict:
    ensure_self(user, body.user_id)
    record = await service.analyze_sentiment(db, user.id, body.message_id, body.content)
    return {
        "success": True,
        "analysis": {
            "overallSentiment": record.overall_sentiment,
            "emotions": record.emotions,
            "stressLevel": record.stress_level,
            "engagementLevel": record.engagement_level,
            "topics": record.topics,
            "contextualFactors": record.contextual_factors,
        },
    }


@router.get("/sentiment/trend/{user_id}")
async def sentiment_trend(
    user_id: str,
    user: CurrentUser,
    db: DB,
    service: MemoryServiceDep,
    days: int = Query(default=7, ge=1, le=365),
) -> dict:
    ensure_self(user, user_id)
    trend = await service.sentiment_trend(db, user.id, limit=days * 10)
    return {"success": True, "sentimentTrend": trend}


@router.post("/relationship/update")
async def update_relationship(
    body: UpdateRelationshipBody, user: CurrentUser, db: DB, service: MemoryServiceDep
) -> dict:
    ensure_self(user, body.user_id)
    r = await service.update_relationship(
        db, user.id, body.ghost_personality_id, body.interaction_data.model_dump(by_alias=True)
    )
    view = relationship_view(r)
    return {
        "success": True,
        "relationship": {
            k: view[k]
            for k in (
                "status",
                "trust",
                "intimacy",
                "fear",
                "affection",
                "conversationCount",
                "totalInteractionTime",
            )
        },
    }


@router.get("/relationship/{user_id}/{ghost_personality_id}")
async def get_relationship(
    user_id: str,
    ghost_personality_id: str,
    user: CurrentUser,
    db: DB,
    service: MemoryServiceDep,
) -> dict:
    ensure_self(user, user_id)
    r = await service.relationship(db, user.id, ghost_personality_id)
    return {"success": True, "relationship": relationship_view(r)}


@router.post("/context", dependencies=[limit("ai")])
async def ai_context(
    body: AIContextBody, user: CurrentUser, db: DB, service: MemoryServiceDep
) -> dict:
    ensure_self(user, body.user_id)
    context = await service.context(db, user.id, body.ghost_personality_id, body.current_message)
    return {"success": True, "context": context}
