"""每个受管启动独有的后台注册入口，不在此通道接收会话事件。"""
from __future__ import annotations

from contextlib import suppress
from dataclasses import dataclass
import os
from pathlib import Path
import secrets
import socket
import struct
import subprocess
import sys
from threading import Lock, Thread
from uuid import UUID

from .discovery import verified_background
from .live_transport import LiveTransport, process_start_time


@dataclass
class Child:
    process: subprocess.Popen
    path: Path
    token: str
    session: UUID


class Registry(LiveTransport):
    def __init__(self, directory: Path, args):
        self.path = directory / "r.sock"
        listener = socket.socket(socket.AF_UNIX)
        try:
            listener.bind(str(self.path))
            self.path.chmod(0o600)
            listener.listen(8)
            super().__init__(listener, self, "register", args.native_pid, args.native_start_time)
        except BaseException:
            listener.close()
            raise
        self.args = args
        self.lock = Lock()
        self.closed = False
        self.children: dict[tuple[int, int], Child] = {}
        self.worker = Thread(target=self.serve_forever, daemon=True)
        self.worker.start()

    @staticmethod
    def peer(request):
        return struct.unpack("3i", request.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[:2]

    def verify_request(self, request, address):
        try:
            pid, uid = self.peer(request)
            return uid == os.geteuid() and process_start_time(pid, foreground=True) is not None
        except OSError:
            return False

    def receive(self, path, message, connection):
        if path != "/register" or set(message) != {"session_id"} or not isinstance(message["session_id"], str):
            return 400, {}
        try:
            session = UUID(message["session_id"])
        except ValueError:
            return 400, {}
        pid, uid = self.peer(connection)
        started = process_start_time(pid, foreground=True)
        if uid != os.geteuid() or started is None:
            return 403, {}
        if pid == self.pid:
            return (200, {"foreground": True}) if started == self.start_time else (403, {})
        executable = self.args.claude_executable
        if not executable or not verified_background(executable, pid, started, session, Path.cwd()):
            return 403, {}
        with self.lock:
            if self.closed or process_start_time(pid, foreground=True) != started:
                return 403, {}
            child = self.children.get((pid, started))
            if child is None:
                if len(self.children) >= 8:
                    return 503, {}
                child = self.spawn(pid, started, session)
                self.children[pid, started] = child
            if child.session != session or child.process.poll() is not None:
                return 409, {}
            return 200, {"socketPath": str(child.path), "token": child.token}

    def spawn(self, pid, started, session):
        path = self.path.with_name(secrets.token_hex(4) + ".sock")
        token = secrets.token_urlsafe(32)
        with socket.socket(socket.AF_UNIX) as listener:
            listener.bind(str(path))
            try:
                path.chmod(0o600)
                listener.listen(12)
                process = subprocess.Popen([
                    sys.executable, "-m", "deskhelm_claude_adapter.live_host",
                    "--listener-fd", str(listener.fileno()), "--bridge", str(self.args.bridge),
                    "--native-pid", str(pid), "--native-start-time", str(started),
                    "--version", self.args.version, "--claude-executable", self.args.claude_executable,
                    "--background", str(session),
                ], env={**os.environ, "DESKHELM_CLAUDE_LIVE_TOKEN": token},
                    pass_fds=(listener.fileno(),), start_new_session=True,
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except BaseException:
                path.unlink(missing_ok=True)
                raise
        return Child(process, path, token, session)

    def active(self, *, finish=False):
        with self.lock:
            for key, child in list(self.children.items()):
                if child.process.poll() is not None:
                    with suppress(OSError):
                        child.path.unlink(missing_ok=True)
                    del self.children[key]
            if finish and not self.children:
                self.closed = True
            return bool(self.children)

    def close(self):
        with self.lock:
            self.closed = True
        self.shutdown()
        self.server_close()
        self.path.unlink(missing_ok=True)
