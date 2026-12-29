"""What the connection service leaves out on a platform (ADR 0079).

The service reports these names, so a surface hides or explains each one
and never offers an action that would only fail.
"""

from __future__ import annotations

from deskhelm_protocol import local

_WINDOWS = ("roots", "discovery", "terminal")
# Linux sets gateways up with OpenSSH and a launcher (ADR 0075).
_LINUX = ("invites",)


def missing() -> tuple[str, ...]:
    return _WINDOWS if local.WINDOWS else _LINUX
