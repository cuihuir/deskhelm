"""Where local protocol v2 peers find each other."""

from __future__ import annotations

import os
from pathlib import Path
import sys


def runtime_directory() -> Path:
    if sys.platform == "win32":
        # The profile's own access list keeps other users out.
        local = os.environ.get("LOCALAPPDATA")
        return (Path(local) if local else Path.home() / "AppData" / "Local") / "DeskHelm" / "run"
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR")
    root = Path(runtime_dir) if runtime_dir else Path("/tmp") / f"deskhelm-{os.getuid()}"
    return root / "deskhelm"


def default_socket_path() -> Path:
    # The user's one Bridge; v2 took this name over from v1 at the switch-over.
    return runtime_directory() / "bridge.sock"
