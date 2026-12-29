"""Keep the host that shares the Codex desktop app's threads running (ADR 0079)."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import time

from deskhelm_protocol import local
from deskhelm_protocol.language import tr
from deskhelm_protocol.local import lock_file
from deskhelm_protocol.paths import runtime_directory

_START_SECONDS = 10


def supported() -> bool:
    return local.WINDOWS


def running() -> bool:
    try:
        os.close(lock_file(runtime_directory() / "codex-desktop.sock.lock"))
    except BlockingIOError:
        return True
    except OSError:
        pass
    return False


def ensure(bridge: Path) -> None:
    """Start the host unless one runs. It outlives this process, like the Bridge."""
    if running():
        return
    runtime = runtime_directory()
    runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor = os.open(runtime / "codex-desktop.log", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        process = subprocess.Popen(
            [sys.executable, "-P", "-m", "deskhelm_codex_adapter.desktop_host", "--socket", str(bridge)],
            cwd=runtime, stdin=subprocess.DEVNULL, stdout=descriptor, stderr=descriptor,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        )
    finally:
        os.close(descriptor)
    deadline = time.monotonic() + _START_SECONDS
    while not running():
        if process.poll() is not None or time.monotonic() >= deadline:
            raise RuntimeError(tr("Codex 接入服务未能启动。"))
        time.sleep(0.1)
