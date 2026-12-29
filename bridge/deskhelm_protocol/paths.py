"""Where local protocol v2 peers find each other."""

from __future__ import annotations

import os
from pathlib import Path
import sys


def _profile_directory() -> Path:
    # The profile's own access list keeps other users out.
    local = os.environ.get("LOCALAPPDATA")
    return (Path(local) if local else Path.home() / "AppData" / "Local") / "DeskHelm"


def _home_directory(variable: str, *fallback: str) -> Path:
    directory = Path(os.environ.get(variable) or ".")
    return (directory if directory.is_absolute() else Path.home().joinpath(*fallback)) / "deskhelm"


def config_directory() -> Path:
    """Saved choices. Windows keeps them in the profile beside the runtime files (ADR 0079)."""
    if sys.platform == "win32":
        return _profile_directory() / "config"
    return _home_directory("XDG_CONFIG_HOME", ".config")


def state_directory() -> Path:
    """Identities and device registries."""
    if sys.platform == "win32":
        return _profile_directory() / "state"
    return _home_directory("XDG_STATE_HOME", ".local", "state")


def runtime_directory() -> Path:
    if sys.platform == "win32":
        return _profile_directory() / "run"
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR")
    root = Path(runtime_dir) if runtime_dir else Path("/tmp") / f"deskhelm-{os.getuid()}"
    return root / "deskhelm"


def default_socket_path() -> Path:
    # The user's one Bridge; v2 took this name over from v1 at the switch-over.
    return runtime_directory() / "bridge.sock"
