"""The interface language: Chinese text is the key of the English catalog (ADR 0082)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
import os

from .english import ENGLISH

LANGUAGES = ("zh", "en")
_ASKED: ContextVar[str] = ContextVar("deskhelm_language", default="")


def language() -> str:
    """The language being answered in, or this computer's."""
    if asked := _ASKED.get():
        return asked
    explicit = os.environ.get("DESKHELM_LANGUAGE", "")
    if explicit in LANGUAGES:
        return explicit
    for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
        if value := os.environ.get(name):
            return "zh" if value.lower().startswith("zh") else "en"
    return "en"


@contextmanager
def speaking(lang: object) -> Iterator[None]:
    """Answer one request in its language; anything else keeps this computer's."""
    token = _ASKED.set(lang if lang in LANGUAGES else "")
    try:
        yield
    finally:
        _ASKED.reset(token)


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


class Later:
    """A text kept for later, worded in the language of whoever reads it."""

    def __init__(self, text: str, /, **values: object) -> None:
        self._text, self._values = text, values

    def __str__(self) -> str:
        return tr(self._text, **self._values)
