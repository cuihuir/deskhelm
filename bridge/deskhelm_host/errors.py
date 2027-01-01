"""Short, plain-text turn failures for the operator interaction stream."""

import re
from uuid import uuid4

from deskhelm_protocol import FactKind
from deskhelm_protocol.language import tr
from deskhelm_protocol.model import MAX_SUMMARY_CHARS

from .driver import FactSink


_LOCATION = re.compile(r"(?i)(?:[a-z][a-z0-9+.-]*://|(?<!\w)(?:[a-z]:[\\/]|~/|/))\S+")
_PRIVATE = re.compile(
    r"""(?ix)
    (?:\b(?:bearer|basic)\s+|\b(?:sk-|gh[pousr]_|github_pat_|eyJ)[\w.-]{6,})
    | (?:authorization|cookie|api[-_ ]?key|token|secret|password|base_url)["']?\s*[:=]
    | (?:\b(?:api[-_ ]?key|password|token|secret)\s+(?:is\s+)?["']?[\w.-]{12,})
    | [\[{<]
    """
)


def error_summary(value: object) -> str:
    """Accept a display message only. Discard dumps, extra lines and sensitive suffixes."""
    if not isinstance(value, str):
        return ""
    lines = value[:4096].strip().splitlines()
    if not lines:
        return ""
    text = "".join(c for c in lines[0] if c.isprintable())
    text = _LOCATION.sub("…", text)
    private = _PRIVATE.search(text)
    if private:
        text = text[:private.start()].rstrip() + "…"
    if not text.strip(" .:…"):
        return ""
    return text if len(text) <= MAX_SUMMARY_CHARS else text[:MAX_SUMMARY_CHARS - 1] + "…"


def emit_turn_error(emit: FactSink, value: object) -> None:
    # Existing Android builds replace a turn's message with the generic failure
    # label. A system row survives both that substitution and operator replay.
    text = error_summary(value)
    if text:
        emit(FactKind.MESSAGE, {"message_ref": uuid4().hex, "role": "system", "phase": "complete"}, {"text": text})


def emit_skipped_output(emit: FactSink) -> None:
    emit(FactKind.MESSAGE, {"message_ref": uuid4().hex, "role": "system", "phase": "complete"},
         {"text": tr("有一条输出过大，DeskHelm 没有显示它。会话继续运行。")})
