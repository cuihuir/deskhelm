"""The interface language: Chinese text is the key of the English catalog (ADR 0082)."""

from __future__ import annotations

import os

from .english import ENGLISH

LANGUAGES = ("zh", "en")


def language() -> str:
    """This computer's language."""
    explicit = os.environ.get("DESKHELM_LANGUAGE", "")
    if explicit in LANGUAGES:
        return explicit
    for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
        if value := os.environ.get(name):
            return "zh" if value.lower().startswith("zh") else "en"
    return "en"


def accepted(header: str | None) -> str:
    """The language an Accept-Language header prefers, or this computer's without one."""
    best, chosen = 0.0, ""
    for part in (header or "")[:256].split(","):
        tag, _, quality = part.strip().partition(";")
        try:
            weight = float(quality.strip().removeprefix("q=")) if quality else 1.0
        except ValueError:
            continue
        if tag and tag != "*" and weight > best:
            best, chosen = weight, "zh" if tag.lower().startswith("zh") else "en"
    return chosen or language()


def tr(text: str, lang: str | None = None, /, **values: object) -> str:
    """The text in a language, with its placeholders filled in."""
    if (lang or language()) == "en":
        text = ENGLISH.get(text, text)
    return text.format(**values) if values else text
