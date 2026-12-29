"""Gateway invitations: one pasted text that lets a computer use one public port (ADR 0080).

An invitation holds a private key, so it is a secret. The gateway admits that
key for its one port and for nothing else.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from deskhelm_protocol.language import Later, tr
import json
import os
from pathlib import Path
from queue import Empty, Queue
import re
import subprocess
import sys
from threading import Event, Thread
import time

from deskhelm_protocol.paths import config_directory
from deskhelm_web.lan import normalize_public_host, normalize_public_port
from deskhelm_web.lan_credentials import _read_private, _write_private

from .link import _MAX_RELAYS, RELAY_NAME

PREFIX = "deskhelm-relay:1:"
_MAX_TEXT = 1024
_PASTED = re.compile(re.escape(PREFIX) + r"[A-Za-z0-9_-]+")
_FILE = "gateway.json"
_OPEN_SECONDS = 20
_INVALID = Later("邀请无效或不完整，请重新复制整段内容。")
_REASONS = {
    "network": Later("无法连接网关，请检查网络"),
    "host_key": Later("网关身份不匹配，已拒绝连接"),
    "refused": Later("网关拒绝了这份邀请，可能已被撤销"),
    "forward": Later("公网端口被占用，这份邀请可能正在另一台电脑上使用"),
    "lost": Later("与网关的连接已断开"),
}


@dataclass(frozen=True)
class Invitation:
    relay: str
    ssh_port: int
    port: int
    seed: bytes
    host_key: bytes
    name: str = "gateway"

    def __post_init__(self) -> None:
        normalize_public_host(self.relay)
        if normalize_public_port(self.ssh_port) == normalize_public_port(self.port):
            raise ValueError(_INVALID)
        if len(self.seed) != 32 or len(self.host_key) != 32 or not RELAY_NAME.fullmatch(self.name):
            raise ValueError(_INVALID)

    def __repr__(self) -> str:
        return f"Invitation({self.relay}:{self.port})"

    def encode(self) -> str:
        fields = [self.relay, self.ssh_port, self.port, _text(self.seed), _text(self.host_key), self.name]
        return PREFIX + _text(json.dumps(fields, separators=(",", ":")).encode())


def _text(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _bytes(text: str) -> bytes:
    return base64.b64decode(text + "=" * (-len(text) % 4), altchars=b"-_", validate=True)


def parse(text: str) -> Invitation:
    # Chat and mail programs break long lines, and people copy a line too many.
    text = "".join(text.split()) if len(text) <= 4 * _MAX_TEXT else ""
    found = _PASTED.search(text)
    if found is None or len(found[0]) > _MAX_TEXT:
        raise ValueError(_INVALID)
    text = found[0]
    try:
        relay, ssh_port, port, seed, host_key, name = json.loads(_bytes(text[len(PREFIX):]))
        return Invitation(relay, ssh_port, port, _bytes(seed), _bytes(host_key), name)
    except (AttributeError, TypeError, ValueError, RecursionError):
        # Never echo what was pasted.
        raise ValueError(_INVALID) from None


# Saved invitations -------------------------------------------------------


def _directory() -> Path:
    return config_directory() / "relay"


def saved() -> dict[str, Path]:
    try:
        names = sorted(entry.name for entry in _directory().iterdir() if RELAY_NAME.fullmatch(entry.name))
    except (FileNotFoundError, NotADirectoryError):
        return {}
    return {name: path for name in names[:_MAX_RELAYS] if (path := _directory() / name / _FILE).is_file()}


def load(path: Path) -> Invitation:
    try:
        return parse(_read_private(path, _MAX_TEXT).decode("ascii"))
    except FileNotFoundError:
        raise RuntimeError(tr("网关配置已移除")) from None
    except ValueError:
        raise RuntimeError(tr("网关配置已损坏，请移除后重新粘贴邀请")) from None


def store(invitation: Invitation) -> str:
    """Keep an invitation. A new one for the same public address replaces the old one."""
    known = saved()
    name, number = invitation.name, 1
    for other, path in known.items():
        try:
            previous = load(path)
        except (OSError, RuntimeError):
            continue
        if (previous.relay, previous.port) == (invitation.relay, invitation.port):
            name = other
            break
    else:
        while name in known:
            number += 1
            name = f"{invitation.name[:36]}-{number}"
        if len(known) >= _MAX_RELAYS:
            raise ValueError(tr("网关数量已达上限，请先移除一个。"))
    path = _directory() / name / _FILE
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    _write_private(path, invitation.encode().encode())
    return name


def remove(name: str) -> None:
    path = saved().get(name)
    if path is not None:
        path.unlink()
        path.parent.rmdir()


# The tunnel --------------------------------------------------------------


def tunnel_tool() -> Path:
    override = os.environ.get("DESKHELM_TUNNEL")
    return Path(override) if override else Path(sys.executable).resolve().parent.parent / "deskhelm-tunnel.exe"


class NativeTunnel:
    """One SSH forward held by DeskHelm's own client. It has SshTunnel's interface."""

    def __init__(self, invitation: Invitation, local_port: int) -> None:
        self.reason = ""
        self._config = json.dumps({
            "relay": invitation.relay, "ssh_port": invitation.ssh_port, "port": invitation.port,
            "local_port": local_port, "seed": base64.b64encode(invitation.seed).decode(),
            "host_key": base64.b64encode(invitation.host_key).decode(),
        }).encode() + b"\n"
        self._process: subprocess.Popen[bytes] | None = None
        self._ready = False

    @property
    def connected(self) -> bool:
        return self._ready and self._process is not None and self._process.poll() is None

    def connect(self, stop: Event | None = None) -> bool:
        self.close()
        stop = stop if stop is not None else Event()
        if stop.is_set():
            return False
        try:
            process = self._process = subprocess.Popen(
                [str(tunnel_tool())], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            process.stdin.write(self._config)
            process.stdin.flush()
        except OSError:
            self.reason = Later("无法启动隧道程序，请重新安装 DeskHelm")
            self.close()
            return False
        lines: Queue[str] = Queue()
        Thread(target=self._read, args=(process, lines), name="deskhelm-tunnel", daemon=True).start()
        deadline = time.monotonic() + _OPEN_SECONDS
        while not stop.is_set() and time.monotonic() < deadline:
            try:
                line = lines.get(timeout=0.1)
            except Empty:
                continue
            if line == "ready":
                self._ready, self.reason = True, ""
                return True
            break
        else:
            self.reason = "" if stop.is_set() else _REASONS["network"]
        self.close()
        return False

    def _read(self, process: subprocess.Popen[bytes], lines: Queue[str]) -> None:
        with process.stdout:
            for line in process.stdout:
                text = line.decode("ascii", "replace").strip()
                if text in _REASONS:
                    self.reason = _REASONS[text]
                lines.put(text)
        lines.put("")

    def close(self) -> None:
        self._ready = False
        process, self._process = self._process, None
        if process is None:
            return
        try:
            # The program ends with its input, also when this service dies.
            process.stdin.close()
        except OSError:
            pass
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
