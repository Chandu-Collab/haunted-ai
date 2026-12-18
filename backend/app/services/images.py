"""Image analysis "as a ghost sees it", using the AI's structured output."""

from typing import Literal

from pydantic import BaseModel, Field

from app.services.ai import AIError, AIProvider, GenerationOptions, ImageInput, single


class EmotionalContext(BaseModel):
    dominantEmotion: str = "curiosity"
    intensity: Literal["low", "medium", "high"] = "medium"
    associations: list[str] = Field(default_factory=list)


class StoryPotential(BaseModel):
    genre: str = "supernatural"
    mood: str = "mysterious"
    elements: list[str] = Field(default_factory=list)
    plotSuggestions: list[str] = Field(default_factory=list)


class ArtisticAnalysis(BaseModel):
    style: str = "unknown"
    composition: str = "balanced"
    lighting: str = "natural"
    symbolism: list[str] = Field(default_factory=list)


class ContextualMeaning(BaseModel):
    culturalReferences: list[str] = Field(default_factory=list)
    historicalContext: str | None = None
    symbolicInterpretation: str = "A window into the ethereal realm"


class ImageAnalysis(BaseModel):
    description: str = "A mysterious image the ghost cannot fully perceive from the beyond"
    mood: str = "enigmatic"
    objects: list[str] = Field(default_factory=list)
    colors: list[str] = Field(default_factory=list)
    atmosphere: str = "otherworldly"
    ghostReaction: str = "The ghost senses something significant, though the details are clouded"
    suggestions: list[str] = Field(
        default_factory=lambda: ["Can you describe what you see?", "What drew you to this image?"]
    )
    emotionalContext: EmotionalContext = Field(default_factory=EmotionalContext)
    visualThemes: list[str] = Field(default_factory=lambda: ["mysterious", "ethereal"])
    narrativeGenres: list[str] = Field(default_factory=lambda: ["supernatural"])
    storyPotential: StoryPotential = Field(default_factory=StoryPotential)
    artisticAnalysis: ArtisticAnalysis = Field(default_factory=ArtisticAnalysis)
    contextualMeaning: ContextualMeaning = Field(default_factory=ContextualMeaning)


async def analyze(
    ai: AIProvider,
    image: ImageInput,
    *,
    personality_id: str | None,
    genre: str | None = None,
    mood: str | None = None,
    depth: str = "detailed",
) -> ImageAnalysis:
    prompt = (
        "Analyse this image as a ghost would see it: describe what is in it, its mood and "
        "colours, the spiritual atmosphere, how a ghost would react, topics a ghost might want "
        "to discuss, and its potential as the seed of a supernatural story."
    )
    if genre:
        prompt += f" Focus on {genre} story elements."
    if mood:
        prompt += f" Emphasise a {mood} mood."
    if depth == "artistic":
        prompt += " Pay close attention to composition, lighting, colour and symbolism."
    if personality_id:
        prompt += f" Speak from the perspective of the ghost personality '{personality_id}'."
    try:
        return await ai.generate_json(
            single(prompt, images=[image]),
            ImageAnalysis,
            options=GenerationOptions(temperature=0.7, max_output_tokens=2048),
        )
    except AIError:
        updates = {"mood": mood} if mood else {}
        return ImageAnalysis(**updates)


def response_prompt(analysis: ImageAnalysis) -> str:
    return (
        f"The ghost sees: {analysis.description}\n"
        f"Mood: {analysis.mood}. Atmosphere: {analysis.atmosphere}.\n"
        f"Objects: {', '.join(analysis.objects)}. Colours: {', '.join(analysis.colors)}.\n"
        f"Ghost reaction: {analysis.ghostReaction}\n"
        "Respond to this image in character, acknowledging what you see and feel."
    )
