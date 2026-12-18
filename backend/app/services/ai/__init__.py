import logging
from collections.abc import AsyncIterator, Sequence

from app.core.config import Settings
from app.services.ai.provider import (
    AIError,
    AIProvider,
    GenerationOptions,
    ImageInput,
    SchemaT,
    Turn,
    single,
)

logger = logging.getLogger(__name__)


class UnavailableProvider:
    """Used when no API key is configured: every call fails, so callers use their fallbacks."""

    async def generate(self, turns: Sequence[Turn], **_) -> str:
        raise AIError("No AI provider configured")

    async def stream(self, turns: Sequence[Turn], **_) -> AsyncIterator[str]:
        raise AIError("No AI provider configured")
        yield ""  # pragma: no cover - makes this an async generator

    async def generate_json(self, turns: Sequence[Turn], schema: type[SchemaT], **_) -> SchemaT:
        raise AIError("No AI provider configured")

    async def embed(self, text: str) -> list[float]:
        raise AIError("No AI provider configured")


def build_provider(settings: Settings) -> AIProvider:
    if not settings.gemini_api_key:
        logger.warning("GEMINI_API_KEY is not set: AI features will use fallback content")
        return UnavailableProvider()
    from app.services.ai.gemini import GeminiProvider

    return GeminiProvider(
        api_key=settings.gemini_api_key,
        model=settings.gemini_model,
        embedding_model=settings.gemini_embedding_model,
        timeout_seconds=settings.ai_timeout_seconds,
    )


__all__ = [
    "AIError",
    "AIProvider",
    "GenerationOptions",
    "ImageInput",
    "Turn",
    "build_provider",
    "single",
]
