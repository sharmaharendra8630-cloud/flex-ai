"""Allow-listed local commands; no user input is passed to a shell."""

from __future__ import annotations

import re
import webbrowser
from datetime import datetime

_HINDI = re.compile(r"[\u0900-\u097f]")
_OPEN_INTENT = re.compile(r"\bopen\b|खोल(?:ो|ना)?", re.IGNORECASE)
_TIME_INTENT = re.compile(
    r"\b(?:what\s+(?:is\s+)?(?:the\s+)?time|current\s+time|"
    r"time\s+kya\s+(?:hai|h|he)|kitne\s+baje|samay\s+kya(?:\s+(?:hai|h|he))?)\b|"
    r"(?:समय\s+क्या(?:\s+है)?|कितने\s+बजे)",
    re.IGNORECASE,
)
_DATE_INTENT = re.compile(
    r"\b(?:what\s+(?:is\s+)?(?:the\s+)?date|today(?:'s|\s+is)\s+date|"
    r"current\s+date|date\s+today)\b|"
    r"\b(?:aaj\s+ki\s+(?:date|tarikh)|aaj\s+(?:ki\s+)?tarikh|tarikh|"
    r"दिनांक|तारीख|आज\s+की\s+तारीख)\b",
    re.IGNORECASE,
)


def route_local_command(message: str) -> str | None:
    """Run a recognized, safe local action and return its spoken response."""
    normalized = message.casefold()
    is_hindi = bool(_HINDI.search(message))

    sites = (
        (("youtube", "यूट्यूब"), "https://www.youtube.com", "YouTube", "यूट्यूब"),
        (("google", "गूगल"), "https://www.google.com", "Google", "गूगल"),
        (("github",), "https://github.com", "GitHub", "GitHub"),
        (("chatgpt",), "https://chatgpt.com", "ChatGPT", "ChatGPT"),
        (("maps",), "https://maps.google.com", "Maps", "Maps"),
    )
    if _OPEN_INTENT.search(message):
        for names, url, english_name, hindi_name in sites:
            if any(name in normalized for name in names):
                opened = webbrowser.open(url, new=2)
                if not opened:
                    return (
                        f"मैं {hindi_name} नहीं खोल सका।"
                        if is_hindi
                        else f"I couldn't open {english_name} in your browser."
                    )
                return f"{hindi_name} खोल दिया है।" if is_hindi else f"{english_name} is open."

    now = datetime.now()
    if _TIME_INTENT.search(message):
        return (
            f"अभी {now.strftime('%I:%M %p')} बजे हैं।"
            if is_hindi
            else f"The time is {now.strftime('%I:%M %p')}."
        )
    if _DATE_INTENT.search(message):
        return (
            f"आज {now.strftime('%d %B %Y')} है।"
            if is_hindi
            else f"Today's date is {now.strftime('%B %d, %Y')}."
        )
    return None
