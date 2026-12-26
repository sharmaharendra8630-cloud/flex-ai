"""Speech-text cleanup helpers."""

from __future__ import annotations

import re

_MARKDOWN_LINK = re.compile(r"\[([^\]]+)\]\((?:https?://)[^)\s]+\)", re.IGNORECASE)
_URL = re.compile(r"https?://[^\s<>]+", re.IGNORECASE)


def sanitize_speech_text(text: str) -> str:
    """Remove URLs while preserving Markdown link labels for speech."""
    text = _MARKDOWN_LINK.sub(r"\1", text)
    text = _URL.sub(" ", text)
    text = text.translate(str.maketrans({"“": "", "”": "", "’": "", "‑": " "}))
    text = re.sub(r"[*#`_•·▪●◦‣]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:1200].rsplit(" ", 1)[0].rstrip() if len(text) > 1200 else text
