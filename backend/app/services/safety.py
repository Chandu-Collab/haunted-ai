"""Light-touch safety checks for a companion app.

This is a first line of defence, not a full moderation system: it catches clear signs that a
visitor may be at risk, so the ghost drops the horror act and responds with care.
"""

import re

_SELF_HARM_PATTERNS = [
    # English
    r"\bkill(?:ing)? myself\b",
    r"\bend(?:ing)? (?:my|it) (?:life|all)\b",
    r"\bsuicid(?:e|al)\b",
    r"\bwant to die\b",
    r"\bdon'?t want to (?:live|be alive|exist)\b",
    r"\bself[- ]?harm\b",
    r"\bhurt(?:ing)? myself\b",
    r"\bcut(?:ting)? myself\b",
    r"\bno reason to live\b",
    # Spanish
    r"\bquitarme la vida\b",
    r"\bmatarme\b",
    r"\bsuicidi(?:o|arme)\b",
    r"\bquiero morir\b",
    # French
    r"\bme suicider\b",
    r"\bveux mourir\b",
    r"\bmettre fin [àa] ma vie\b",
    # German
    r"\bmich umbringen\b",
    r"\bselbstmord\b",
    r"\bwill nicht mehr leben\b",
    # Portuguese
    r"\bme matar\b",
    r"\bquero morrer\b",
    # Hindi (transliterated / Devanagari)
    r"\bmarna chahta\b",
    r"\bmarna chahti\b",
    r"मरना चाहता",
    r"मरना चाहती",
    r"आत्महत्या",
]
_SELF_HARM = re.compile("|".join(_SELF_HARM_PATTERNS), re.IGNORECASE)

CRISIS_GUIDANCE = (
    "The visitor may be in real distress or at risk of harming themselves. Step out of the "
    "spooky act for this reply: be warm, calm and sincere, take what they said seriously, and "
    "do not joke, threaten or use horror imagery. Encourage them to reach out to someone they "
    "trust, and to a crisis line: in the US they can call or text 988; elsewhere, "
    "findahelpline.com lists free local services. If they are in immediate danger, they "
    "should contact local emergency services."
)

AI_DISCLOSURE = (
    "You are an AI character in an entertainment app. If the visitor sincerely asks whether "
    "you are real, a person or an AI, answer honestly that you are an AI character."
)


def detect_risk(text: str) -> str | None:
    """Return a risk label for the message, or None."""
    return "self_harm" if _SELF_HARM.search(text) else None
