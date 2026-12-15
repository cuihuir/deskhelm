"""Translate Claude's AskUserQuestion without exposing vendor tool input."""

from __future__ import annotations

from typing import Any

from deskhelm_protocol.model import MAX_OPTIONS, MAX_QUESTIONS, answers_field, questions_field


QUESTION_TOOL = "AskUserQuestion"


def questions(value: object) -> tuple[dict[str, Any], ...]:
    """Keep the entire group together. Claude keys its answers by exact question text."""
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_QUESTIONS:
        return ()
    items = []
    for index, raw in enumerate(value):
        if not isinstance(raw, dict) or raw.get("secret") or raw.get("isSecret"):
            return ()
        options = raw.get("options")
        if not isinstance(options, list) or not 1 <= len(options) <= MAX_OPTIONS:
            return ()
        items.append({
            "id": str(index), "header": raw.get("header", ""), "title": raw.get("question"),
            "options": options, "other": True, "multi": raw.get("multiSelect", False),
        })
    try:
        parsed = questions_field(items)
        for item in parsed:
            labels = [option["label"] for option in item["options"]]
            if len(labels) != len(set(labels)):
                return ()
        if len({item["title"] for item in parsed}) != len(parsed):
            return ()
        return parsed
    except ValueError:
        return ()


def answer_map(items: tuple[dict[str, Any], ...], value: object) -> dict[str, str] | None:
    """Validate the whole operator response before releasing the original call."""
    try:
        answers = answers_field(value)
    except ValueError:
        return None
    if set(answers) != {item["id"] for item in items}:
        return None
    result = {}
    for item in items:
        selected = answers[item["id"]]
        labels = {option["label"] for option in item["options"]}
        if (len(selected) > 1 and not item.get("multi")
                or len(set(selected)) != len(selected) or len(set(selected) - labels) > 1
                or any(not answer.strip() for answer in selected)):
            return None
        result[item["title"]] = ", ".join(selected)
    return result
