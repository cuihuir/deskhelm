"""Listener preferences for each local Bridge socket."""

from __future__ import annotations

from hashlib import sha256
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from .http import normalize_web_port

DEFAULT_PORT = 8766


def web_port_path(socket_path: Path) -> Path:
    config_home = Path(os.environ.get("XDG_CONFIG_HOME", ""))
    if not config_home.is_absolute():
        config_home = Path.home() / ".config"
    digest = sha256(os.fsencode(socket_path.resolve())).hexdigest()
    return config_home / "deskhelm" / "bridges" / digest / "web-port"


def load_web_port(path: Path) -> int:
    try:
        with path.open("rb") as handle:
            value = handle.read(7)
    except FileNotFoundError:
        return DEFAULT_PORT
    # The stored format is one to five decimal digits and a newline.
    if not value.endswith(b"\n") or not value[:-1].isdigit() or len(value) > 6:
        raise ValueError("saved web port is invalid")
    return normalize_web_port(int(value))


def save_web_port(path: Path, port: int) -> None:
    save_preference(path, str(normalize_web_port(port)))


def save_preference(path: Path, value: str) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    handle = NamedTemporaryFile(mode="w", encoding="ascii", dir=path.parent, delete=False)
    temporary = Path(handle.name)
    try:
        with handle:
            handle.write(f"{value}\n")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
