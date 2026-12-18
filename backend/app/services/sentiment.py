"""Fast keyword-based mood detection, used on every chat message (no AI call needed)."""

import re
from datetime import datetime
from typing import Any

_EMOTION_KEYWORDS: dict[str, list[str]] = {
    "joy": [
        "happy",
        "excited",
        "delighted",
        "cheerful",
        "elated",
        "joyful",
        "thrilled",
        "wonderful",
        "amazing",
        "fantastic",
    ],
    "sadness": [
        "sad",
        "depressed",
        "melancholy",
        "sorrowful",
        "gloomy",
        "miserable",
        "heartbroken",
        "lonely",
        "blue",
    ],
    "anger": [
        "angry",
        "furious",
        "mad",
        "irritated",
        "annoyed",
        "rage",
        "frustrated",
        "livid",
        "hate",
    ],
    "fear": [
        "scared",
        "afraid",
        "terrified",
        "nervous",
        "anxious",
        "worried",
        "panicked",
        "frightened",
        "horrified",
    ],
    "surprise": [
        "surprised",
        "shocked",
        "amazed",
        "astonished",
        "stunned",
        "bewildered",
        "startled",
        "wow",
    ],
    "disgust": ["disgusted", "revolted", "sickened", "repulsed", "nauseated", "appalled"],
    "trust": ["trust", "confident", "secure", "reliable", "faithful", "believe", "comfortable"],
    "anticipation": [
        "eager",
        "hopeful",
        "optimistic",
        "looking forward",
        "can't wait",
        "anticipating",
    ],
}
_POSITIVE = [
    "good",
    "great",
    "excellent",
    "awesome",
    "love",
    "like",
    "enjoy",
    "perfect",
    "beautiful",
    "wonderful",
]
_NEGATIVE = [
    "bad",
    "terrible",
    "awful",
    "hate",
    "dislike",
    "horrible",
    "worst",
    "disappointed",
    "frustrated",
]
_NEGATIVE_EMOTIONS = ("sadness", "anger", "fear")
_INTENSIFIERS = ["very", "extremely", "incredibly", "absolutely", "completely"]

_TOPIC_KEYWORDS: dict[str, list[str]] = {
    "music": ["music", "song", "band", "artist", "album", "concert"],
    "movies": ["movie", "film", "cinema", "actor", "director"],
    "games": ["game", "gaming", "video game"],
    "books": ["book", "read", "author", "novel"],
    "travel": ["travel", "trip", "vacation", "country", "city"],
    "food": ["food", "eat", "cook", "recipe", "restaurant"],
    "technology": ["computer", "tech", "software", "app", "internet"],
    "sports": ["sport", "team", "match", "player"],
    "work": ["work", "job", "career", "office", "business"],
    "family": ["family", "parent", "child", "sister", "brother"],
    "relationships": ["love", "relationship", "friend", "dating"],
    "health": ["health", "doctor", "exercise", "medical"],
    "emotions": ["feel", "emotion", "sad", "happy", "angry", "scared"],
    "future": ["future", "plan", "goal", "dream", "hope"],
}


def _contains_word(text: str, keyword: str) -> bool:
    return re.search(rf"\b{re.escape(keyword)}\b", text) is not None


def analyze_mood(text: str) -> dict[str, Any]:
    normalized = text.lower()
    counts = {
        emotion: sum(1 for k in keywords if _contains_word(normalized, k))
        for emotion, keywords in _EMOTION_KEYWORDS.items()
    }
    total = sum(counts.values())
    emotions = {e: (c / total if total else 0.0) for e, c in counts.items()}

    dominant, confidence = "neutral", 0.0
    for emotion, score in emotions.items():
        if score > confidence:
            dominant, confidence = emotion, score

    # Polarity: plain positive/negative words plus the emotion words found above.
    score = (
        sum(_contains_word(normalized, w) for w in _POSITIVE)
        + counts.get("joy", 0)
        - sum(_contains_word(normalized, w) for w in _NEGATIVE)
        - sum(counts.get(e, 0) for e in _NEGATIVE_EMOTIONS)
    )
    sentiment = "positive" if score > 0 else "negative" if score < 0 else "neutral"

    intensity_hits = sum(_contains_word(normalized, w) for w in _INTENSIFIERS)
    intensity_hits += 1 if "!" in text else 0
    intensity = "high" if intensity_hits > 2 else "medium" if intensity_hits > 0 else "low"

    return {
        "dominant": dominant,
        "confidence": confidence,
        "emotions": emotions,
        "sentiment": sentiment,
        "intensity": intensity,
        "overallSentiment": max(-1.0, min(1.0, score / 3)),
        "topics": detect_topics(text),
    }


def detect_topics(text: str) -> list[str]:
    normalized = text.lower()
    return [
        topic
        for topic, keywords in _TOPIC_KEYWORDS.items()
        if any(_contains_word(normalized, k) for k in keywords)
    ]


def time_of_day(now: datetime | None = None) -> str:
    hour = (now or datetime.now()).hour
    if 5 <= hour < 7:
        return "dawn"
    if 7 <= hour < 12:
        return "morning"
    if 12 <= hour < 17:
        return "afternoon"
    if 17 <= hour < 20:
        return "evening"
    if 20 <= hour < 24:
        return "night"
    return "midnight"


def contextual_factors(conversation_length: int = 0) -> dict[str, Any]:
    return {
        "timeOfDay": time_of_day(),
        "roomAtmosphere": "mysterious",
        "conversationLength": conversation_length,
        "userEngagement": "medium",
    }
