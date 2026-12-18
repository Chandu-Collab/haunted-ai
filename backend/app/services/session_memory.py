"""What the ghosts remember about one chat session (name, interests, recent topics).

Stored in the `session_memories` table, so it survives restarts and redeploys.
"""

import re
from collections import Counter
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import SessionMemory

_MAX_EMOTIONS = 20
_MAX_INTERESTS = 12
_MAX_SHARED = 10
_MAX_PER_GHOST = 8

_NAME_PATTERN = re.compile(r"\b(?:i'm|i am|my name is|call me)\s+([A-Z][a-zA-Z]{1,30})\b")
_INTEREST_PATTERN = re.compile(
    r"\b(?:i (?:really )?(?:love|enjoy|like)|i'm (?:into|passionate about|a fan of)|"
    r"my favou?rite \w+ is)\s+([a-z][a-z' -]{2,40})",
    re.IGNORECASE,
)
# Words after "I'm" that are states, not names.
_NOT_NAMES = {
    "Not",
    "So",
    "Just",
    "Very",
    "Really",
    "Feeling",
    "Going",
    "Here",
    "Fine",
    "Good",
    "Okay",
    "Ok",
    "Sad",
    "Happy",
    "Tired",
    "Bored",
    "Scared",
    "Back",
    "Sorry",
}


def empty_profile() -> dict[str, Any]:
    return {
        "name": None,
        "interests": [],
        "frequentEmotions": [],
        "communicationStyle": "casual",
        "sharedMemories": [],
        "personalities": {},
    }


async def load(db: AsyncSession, session_id: str) -> SessionMemory:
    record = await db.get(SessionMemory, session_id)
    if record is None:
        record = SessionMemory(session_id=session_id, profile=empty_profile())
        db.add(record)
    return record


def learn_from_message(profile: dict[str, Any], message: str, mood: dict[str, Any]) -> dict:
    """Return an updated copy of the profile (JSON columns need a new object to be saved)."""
    p = {**empty_profile(), **profile}
    p["frequentEmotions"] = [*p["frequentEmotions"], mood.get("dominant", "neutral")][
        -_MAX_EMOTIONS:
    ]

    if not p["name"] and (match := _NAME_PATTERN.search(message)):
        candidate = match.group(1)
        if candidate not in _NOT_NAMES:
            p["name"] = candidate

    for match in _INTEREST_PATTERN.finditer(message):
        interest = " ".join(match.group(1).split()[:3]).strip(" .,!?")
        if interest and interest not in p["interests"]:
            p["interests"] = [*p["interests"], interest][-_MAX_INTERESTS:]

    if len(message) > 200:
        p["communicationStyle"] = "thoughtful"
    elif any(marker in message.lower() for marker in ("!", "lol", "haha")):
        p["communicationStyle"] = "playful"
    return p


def record_exchange(profile: dict[str, Any], personality_id: str, topics: list[str]) -> dict:
    p = {**empty_profile(), **profile}
    ghosts = dict(p["personalities"])
    entry = {
        "conversationCount": 0,
        "topics": [],
        "relationship": "new",
        **ghosts.get(personality_id, {}),
    }
    entry["conversationCount"] += 1
    for topic in topics:
        if topic not in entry["topics"]:
            entry["topics"] = [*entry["topics"], topic][-_MAX_PER_GHOST:]
    count = entry["conversationCount"]
    entry["relationship"] = (
        "close"
        if count > 20
        else "familiar"
        if count > 10
        else "acquainted"
        if count > 3
        else "new"
    )
    ghosts[personality_id] = entry
    p["personalities"] = ghosts
    if topics:
        p["sharedMemories"] = [*p["sharedMemories"], f"talked about {', '.join(topics)}"][
            -_MAX_SHARED:
        ]
    return p


def memory_prompt(profile: dict[str, Any], personality_id: str) -> str:
    p = {**empty_profile(), **profile}
    lines: list[str] = []
    if p["name"]:
        lines.append(f"The visitor's name is {p['name']}.")
    if p["interests"]:
        lines.append(f"They have mentioned liking: {', '.join(p['interests'][-5:])}.")
    if p["frequentEmotions"]:
        common = Counter(e for e in p["frequentEmotions"] if e != "neutral").most_common(1)
        if common:
            lines.append(f"They have often seemed to feel {common[0][0]}.")
    lines.append(f"Their way of talking is {p['communicationStyle']}.")

    ghost = p["personalities"].get(personality_id)
    if ghost:
        lines.append(
            f"You have spoken with them {ghost['conversationCount']} times before "
            f"(relationship: {ghost['relationship']})."
        )
        if ghost["topics"]:
            lines.append(f"Topics you have discussed together: {', '.join(ghost['topics'])}.")
    else:
        lines.append("This is your first conversation with this visitor.")
    return "\n".join(lines)
