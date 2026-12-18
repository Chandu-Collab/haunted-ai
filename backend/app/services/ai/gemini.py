"""Google Gemini implementation of AIProvider, using the official `google-genai` SDK."""

import asyncio
import logging
from collections.abc import AsyncIterator, Sequence

from google import genai
from google.genai import types
from pydantic import ValidationError

from app.services.ai.provider import (
    AIError,
    GenerationOptions,
    SchemaT,
    Turn,
)

logger = logging.getLogger(__name__)


class GeminiProvider:
    def __init__(
        self, api_key: str, model: str, embedding_model: str, timeout_seconds: float
    ) -> None:
        if not api_key:
            raise AIError("GEMINI_API_KEY is not set")
        self._client = genai.Client(api_key=api_key)
        self._model = model
        self._embedding_model = embedding_model
        self._timeout = timeout_seconds

    @staticmethod
    def _contents(turns: Sequence[Turn]) -> list[types.Content]:
        contents = []
        for turn in turns:
            parts = [types.Part.from_bytes(data=i.data, mime_type=i.mime_type) for i in turn.images]
            parts.append(types.Part.from_text(text=turn.text))
            contents.append(types.Content(role=turn.role, parts=parts))
        return contents

    @staticmethod
    def _config(
        system: str | None, options: GenerationOptions, **extra
    ) -> types.GenerateContentConfig:
        return types.GenerateContentConfig(
            system_instruction=system,
            temperature=options.temperature,
            max_output_tokens=options.max_output_tokens,
            **extra,
        )

    async def generate(
        self,
        turns: Sequence[Turn],
        *,
        system: str | None = None,
        options: GenerationOptions = GenerationOptions(),
    ) -> str:
        try:
            response = await asyncio.wait_for(
                self._client.aio.models.generate_content(
                    model=self._model,
                    contents=self._contents(turns),
                    config=self._config(system, options),
                ),
                timeout=self._timeout,
            )
        except Exception as exc:
            logger.warning("Gemini generate failed: %s", exc)
            raise AIError(str(exc)) from exc
        text = (response.text or "").strip()
        if not text:
            raise AIError("Gemini returned an empty response")
        return text

    async def stream(
        self,
        turns: Sequence[Turn],
        *,
        system: str | None = None,
        options: GenerationOptions = GenerationOptions(),
    ) -> AsyncIterator[str]:
        try:
            chunks = await self._client.aio.models.generate_content_stream(
                model=self._model,
                contents=self._contents(turns),
                config=self._config(system, options),
            )
            async for chunk in chunks:
                if chunk.text:
                    yield chunk.text
        except Exception as exc:
            logger.warning("Gemini stream failed: %s", exc)
            raise AIError(str(exc)) from exc

    async def generate_json(
        self,
        turns: Sequence[Turn],
        schema: type[SchemaT],
        *,
        system: str | None = None,
        options: GenerationOptions = GenerationOptions(),
    ) -> SchemaT:
        try:
            response = await asyncio.wait_for(
                self._client.aio.models.generate_content(
                    model=self._model,
                    contents=self._contents(turns),
                    config=self._config(
                        system,
                        options,
                        response_mime_type="application/json",
                        response_schema=schema,
                    ),
                ),
                timeout=self._timeout,
            )
        except Exception as exc:
            logger.warning("Gemini JSON generation failed: %s", exc)
            raise AIError(str(exc)) from exc
        try:
            return schema.model_validate_json(response.text or "")
        except ValidationError as exc:
            raise AIError(f"Gemini returned JSON that does not match {schema.__name__}") from exc

    async def embed(self, text: str) -> list[float]:
        try:
            result = await asyncio.wait_for(
                self._client.aio.models.embed_content(
                    model=self._embedding_model,
                    contents=text,
                    config=types.EmbedContentConfig(output_dimensionality=768),
                ),
                timeout=self._timeout,
            )
        except Exception as exc:
            logger.warning("Gemini embedding failed: %s", exc)
            raise AIError(str(exc)) from exc
        if not result.embeddings or not result.embeddings[0].values:
            raise AIError("Gemini returned no embedding")
        return list(result.embeddings[0].values)
