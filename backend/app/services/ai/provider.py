"""The interface every AI provider implements. Routes and services depend only on this."""

from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from typing import Literal, Protocol, TypeVar

from pydantic import BaseModel

SchemaT = TypeVar("SchemaT", bound=BaseModel)


class AIError(Exception):
    """The provider failed or returned something unusable. Callers fall back gracefully."""


@dataclass(frozen=True)
class ImageInput:
    data: bytes
    mime_type: str = "image/jpeg"


@dataclass(frozen=True)
class Turn:
    role: Literal["user", "model"]
    text: str
    images: Sequence[ImageInput] = field(default_factory=tuple)


@dataclass(frozen=True)
class GenerationOptions:
    temperature: float = 0.8
    max_output_tokens: int = 600


class AIProvider(Protocol):
    async def generate(
        self,
        turns: Sequence[Turn],
        *,
        system: str | None = None,
        options: GenerationOptions = GenerationOptions(),
    ) -> str: ...

    def stream(
        self,
        turns: Sequence[Turn],
        *,
        system: str | None = None,
        options: GenerationOptions = GenerationOptions(),
    ) -> AsyncIterator[str]: ...

    async def generate_json(
        self,
        turns: Sequence[Turn],
        schema: type[SchemaT],
        *,
        system: str | None = None,
        options: GenerationOptions = GenerationOptions(),
    ) -> SchemaT: ...

    async def embed(self, text: str) -> list[float]: ...


def single(text: str, images: Sequence[ImageInput] = ()) -> list[Turn]:
    """A one-message conversation."""
    return [Turn(role="user", text=text, images=tuple(images))]
