"""The desktop manager's private backend: JSON lines on stdin and stdout (ADR 0077).

It answers what does not need the connection service, starts that service, and
passes every other request to it unchanged over the service's private socket.
"""

from __future__ import annotations

import argparse
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import socket
import subprocess
import sys
from threading import Thread
import time

from deskhelm_host.bridge_process import bridge_protocol
from deskhelm_protocol.language import speaking, tr
from deskhelm_protocol.paths import default_socket_path

from . import codex_desktop, discovery, startup
from .features import missing
from .pair import lan_choice
from .serve_control import _open, attach, ensure_local
from .serve_manage import REPLY_LIMIT, REQUEST_LIMIT, ManageError, product_version, reply

_START_SECONDS = 40
_REQUEST_SECONDS = 30
_BRIDGE_SECONDS = 5


class Manager:
    def __init__(self, path: Path, *, lan_port: int) -> None:
        self.path = path
        self.lan_port = lan_port
        self.default = path == default_socket_path()
        self.service: socket.socket | None = None

    def handle(self, request: dict) -> bytes:
        with speaking(request.get("language")):
            return self._handle(request)

    def _handle(self, request: dict) -> bytes:
        try:
            method = request.get("method")
            params = request.get("params", {})
            if not isinstance(params, dict):
                raise ManageError("invalid_request", tr("请求无效。"))
            if method == "state":
                return reply(request, self._state())
            if method == "start":
                return reply(request, self._start(params))
            if method == "autostart":
                return reply(request, self._autostart(params.get("enabled")))
            answer = self._forward(request)
            if method == "stop":
                self._wait_stopped()
            return answer
        except ManageError as error:
            return reply(request, error=error)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
            message = error.strerror if isinstance(error, OSError) and error.strerror else str(error)
            return reply(request, error=ManageError("failed", message))

    def close(self) -> None:
        if self.service is not None:
            self.service.close()
            self.service = None

    # Local state -------------------------------------------------------

    def _state(self) -> dict:
        # Reading is safe to repeat: the second try tells a service that has
        # stopped since the last request from one that cannot answer.
        for last in (False, True):
            try:
                return self._local("running", "", self._status(_REQUEST_SECONDS))
            except ManageError as error:
                if error.body["code"] == "service_stopped":
                    return self._local("stopped", "")
                if last:
                    return self._local("failed", error.body["message"])
        raise AssertionError

    def _local(self, service: str, message: str, connections: dict | None = None) -> dict:
        state = {"version": product_version(), "socket": str(self.path), "service": service, "message": message,
                 "connections": connections, "unsupported": list(missing()),
                 "codex_host": codex_desktop.running() if self.default and codex_desktop.supported() else None}
        if connections is not None:
            return {**state, "bridge": connections["bridge"], "discovery": connections["discovery"]}
        return {**state, "bridge": bridge_protocol(self.path) == "v2",
                "discovery": discovery.running() if self.default and discovery.SUPPORTED else None}

    def _autostart_state(self) -> str:
        if not self.default:
            return "other_bridge"
        if not discovery.SUPPORTED:
            # No systemd user unit: there the manager owns its own login entry.
            return "unavailable"
        try:
            return "on" if startup.enabled() else "off"
        except (OSError, RuntimeError, subprocess.SubprocessError):
            return "unavailable"

    def _autostart(self, enabled: object) -> dict:
        if enabled is None:
            return {"autostart": self._autostart_state()}
        if type(enabled) is not bool or not self.default:
            raise ManageError("invalid_request", tr("登录自启仅适用于默认 Bridge。"))
        if not discovery.SUPPORTED:
            raise ManageError("unsupported", tr("这个系统上的登录自启由管理器设置。"))
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            startup._configure(enabled)
        return {"autostart": self._autostart_state()}

    # The connection service --------------------------------------------

    def _start(self, params: dict) -> dict:
        """Start or repair the service, or report which LAN address to choose."""
        host, skip_lan = params.get("host"), params.get("skip_lan", False)
        if host is not None and not isinstance(host, str) or type(skip_lan) is not bool:
            raise ManageError("invalid_request", tr("请求无效。"))
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as output:
            ready = ensure_local(self.path)
        if not ready:
            raise ManageError("local_failed", output.getvalue().strip() or tr("本机服务未能启动。"))
        if self.service is not None:
            try:
                self._status(_REQUEST_SECONDS)
            except ManageError:
                self.close()
        if self.service is None:
            args = argparse.Namespace(socket=self.path, web_port=None, lan_port=self.lan_port, host=None,
                                      no_lan=skip_lan, no_relay=False, launch_project=[], launch_root=[], options="")
            self.service, process = _open(args, lambda path: self._choose(path, host))
            if process is not None:
                # The service outlives this call. Reap it if it stops first.
                Thread(target=process.wait, daemon=True).start()
        # The first answer can come before the listeners reach the Bridge.
        deadline = time.monotonic() + _BRIDGE_SECONDS
        while not self._status(_START_SECONDS)["bridge"] and time.monotonic() < deadline:
            time.sleep(0.1)
        return {}

    def _wait_stopped(self) -> None:
        # The service closes its listeners before it gives up its name.
        self.close()
        deadline = time.monotonic() + _REQUEST_SECONDS
        while time.monotonic() < deadline:
            try:
                attach(self.path).close()
            except ConnectionRefusedError:
                return
            except (OSError, RuntimeError):
                pass
            time.sleep(0.1)
        raise ManageError("failed", tr("连接服务仍在停止，请稍后查看状态。"))

    def _status(self, timeout: float) -> dict:
        answer = json.loads(self._forward({"id": 0, "method": "status"}, timeout))
        if "error" in answer:
            raise ManageError(**answer["error"])
        return answer["result"]

    @staticmethod
    def _choose(path: Path, wanted: str | None) -> tuple[str, bool]:
        host, addresses = lan_choice(path)
        if wanted is None and host:
            return host, False
        if wanted in addresses:
            return wanted, True
        raise ManageError("choose_lan", tr("选择与手机同一网络的地址。"), addresses=[
            {"address": address, "interface": interface} for address, interface in addresses.items()])

    def _forward(self, request: dict, timeout: float = _REQUEST_SECONDS) -> bytes:
        data = json.dumps(request).encode()
        if len(data) > REQUEST_LIMIT:
            raise ManageError("too_large", tr("请求过长。"))
        if self.service is None:
            try:
                self.service = attach(self.path)
            except ConnectionRefusedError:
                raise ManageError("service_stopped", tr("连接服务未运行。")) from None
        self.service.settimeout(timeout)
        try:
            self.service.send(data)
            answer = self.service.recv(REPLY_LIMIT + 1)
        except OSError:
            # Never send again: a request that reached the service may have run.
            self.close()
            raise ManageError("disconnected", tr("连接服务没有回应，操作结果未知，请查看最新状态。")) from None
        if not answer:
            self.close()
            raise ManageError("disconnected", tr("连接服务已断开。若是旧版本，请在终端运行 deskhelm，输入 q 停止后重新启动。"))
        if answer.startswith(b"error "):
            self.close()
            raise ManageError("start_failed", answer[6:].decode())
        return answer


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="deskhelm _manager", description="Backend of the desktop manager.")
    parser.add_argument("--socket", type=Path, default=default_socket_path())
    parser.add_argument("--lan-port", type=int, default=8767)
    args = parser.parse_args(argv)
    if not args.socket.is_absolute():
        parser.error("--socket must be absolute")
    manager = Manager(args.socket, lan_port=args.lan_port)
    try:
        while line := sys.stdin.buffer.readline(REQUEST_LIMIT + 1):
            try:
                request = json.loads(line)
                if len(line) > REQUEST_LIMIT or not isinstance(request, dict):
                    raise ValueError
            except (ValueError, RecursionError):
                return 2
            sys.stdout.buffer.write(manager.handle(request) + b"\n")
            sys.stdout.buffer.flush()
    except (BrokenPipeError, KeyboardInterrupt):
        pass
    finally:
        manager.close()
    return 0
