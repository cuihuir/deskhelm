"""Structured requests from the desktop manager to the connection service (ADR 0077).

They arrive on the terminal menu's private socket, run on its one loop and use
the same gateway, directory and device objects, so both views share one state.
"""

from __future__ import annotations

from collections.abc import Callable
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
import socket
import time
from typing import TYPE_CHECKING, Any

from deskhelm_client.texts import activity_text, presence_only
from deskhelm_protocol.language import speaking, tr
from deskhelm_web.lan import LanSurface, PAIR_CODE_LIFETIME_SECONDS

from . import discovery
from .features import missing

if TYPE_CHECKING:
    from .serve import _Console

REQUEST_LIMIT = 16 * 1024
REPLY_LIMIT = 128 * 1024
MAX_CLIENTS = 4
_MAX_SESSIONS = 64
_MAX_TEXT = 160
_FEATURES = {"relay_add": "invites", "relay_remove": "invites", "root_add": "roots", "root_remove": "roots"}


class ManageError(Exception):
    def __init__(self, code: str, message: object, **details: Any) -> None:
        message = str(message)
        super().__init__(message)
        self.body = {"code": code, "message": message, **details}


def reply(request: dict, result: object = None, error: ManageError | None = None) -> bytes:
    body = {"id": request.get("id"), **({"result": result} if error is None else {"error": error.body})}
    data = json.dumps(body).encode()
    if len(data) > REPLY_LIMIT:
        return reply(request, error=ManageError("too_large", tr("返回内容过长。")))
    return data


def product_version() -> str:
    try:
        return version("deskhelm")
    except PackageNotFoundError:
        return ""


def _text(params: dict, name: str) -> str:
    value = params.get(name)
    if not isinstance(value, str):
        raise ManageError("invalid_request", tr("请求无效。"))
    return value


class _Offer:
    """A pairing code shown by one client. It ends when that client leaves."""

    def __init__(self, listener: LanSurface) -> None:
        self.listener = listener
        self.devices = set(listener.list_devices())
        self.uri = listener.issue_pairing()
        self.number = listener.pairing_offer

    def state(self) -> str:
        state = self.listener.pairing_status(self.number)
        if state == "inactive" and self.listener.serving and set(self.listener.list_devices()) - self.devices:
            return "used"
        return state

    def clear(self) -> None:
        self.listener.clear_pairing(self.number)


class Management:
    def __init__(self, console: _Console, path: Path, failure: Callable[[Exception], str]) -> None:
        self.console = console
        self.path = path
        self.failure = failure
        self.clients: dict[socket.socket, _Offer | None] = {}
        self.roots_changed = False
        self.remote_changed = False
        self.stopping = False
        self._methods: dict[str, Callable[[socket.socket, dict], object]] = {
            "status": lambda client, params: self._status(),
            "sessions": lambda client, params: self._sessions(),
            "web_sign_in": lambda client, params: self._web_sign_in(),
            "relay_connect": self._relay_connect,
            "relay_disable": self._relay_disable,
            "relay_add": self._relay_add,
            "relay_remove": self._relay_remove,
            "pair_issue": self._pair_issue,
            "pair_status": self._pair_status,
            "pair_clear": self._pair_clear,
            "device_revoke": self._device_revoke,
            "root_add": self._root_add,
            "root_remove": self._root_remove,
            "remote_pause": self._remote_pause,
            "remote_resume": self._remote_resume,
            "stop": self._stop,
        }

    # Connections -------------------------------------------------------

    def serve(self, client: socket.socket, request: dict | None) -> None:
        """Answer one request. A client that left or sent something else is dropped."""
        if request is None:
            self._drop(client)
            return
        with speaking(request.get("language")):
            self._answer(client, request)

    def _answer(self, client: socket.socket, request: dict) -> None:
        if client not in self.clients and len(self.clients) >= MAX_CLIENTS:
            answer = reply(request, error=ManageError("busy", tr("已打开过多管理窗口，请先关闭一个。")))
            with client:
                try:
                    client.send(answer)
                except OSError:
                    pass
            return
        self.clients.setdefault(client, None)
        client.settimeout(1)
        try:
            answer = reply(request, self._run(client, request))
        except ManageError as error:
            answer = reply(request, error=error)
        except (OSError, RuntimeError, ValueError) as error:
            answer = reply(request, error=ManageError("failed", self.failure(error)))
        try:
            client.send(answer)
        except OSError:
            self._drop(client)

    def close(self) -> None:
        for client in list(self.clients):
            self._drop(client)

    def _drop(self, client: socket.socket) -> None:
        self._clear(client)
        self.clients.pop(client, None)
        client.close()

    def _clear(self, client: socket.socket) -> None:
        offer = self.clients.get(client)
        if offer is not None:
            offer.clear()
            self.clients[client] = None

    def _run(self, client: socket.socket, request: dict) -> object:
        params = request.get("params", {})
        method = self._methods.get(str(request.get("method")))
        if method is None:
            raise ManageError("unknown_method", tr("连接服务不支持这个操作，请重新启动连接服务。"))
        if not isinstance(params, dict):
            raise ManageError("invalid_request", tr("请求无效。"))
        if _FEATURES.get(request["method"]) in missing():
            raise ManageError("unsupported", tr("这个系统上的 DeskHelm 暂不支持这个操作。"))
        return method(client, params)

    # State -------------------------------------------------------------

    def _surfaces(self) -> list:
        forwards = self.console.relays.forwards.values() if self.console.relays else ()
        return [surface for surface in (self.console.web, self.console.lan, *(f.web for f in forwards)) if surface]

    def _status(self) -> dict[str, Any]:
        console, relays, directories = self.console, self.console.relays, self.console.directories
        surfaces = self._surfaces()
        sessions = [view for surface in surfaces[:1] for view in surface.client.console().sessions.values()]
        observed = sum(map(presence_only, sessions))
        return {
            "version": product_version(),
            "bridge": any(surface.client.connected for surface in surfaces),
            "discovery": discovery.running() if console.default_bridge and discovery.SUPPORTED else None,
            # The sign-in token stays out of the status, which is polled.
            "web": self._listener_view(console.web, console.status["web"]),
            "lan": self._listener_view(console.lan, console.status["lan"]),
            "paused": console.paused,
            "relays": [self._relay_view(name) for name in relays.launchers],
            "relays_notice": str(relays.notice),
            "roots": [{"name": name, "path": str(root.path) if str(root.path).isprintable() else repr(str(root.path)),
                       "key": f"{root.device}:{root.inode}"} for name, root in directories.roots.items()],
            "roots_locked": directories.explicit,
            "roots_notice": str(directories.notice),
            "sessions": {"controllable": len(sessions) - observed, "observed": observed},
            "unsupported": list(missing()),
        }

    @staticmethod
    def _listener_view(surface: Any, message: str) -> dict[str, Any]:
        if surface is None or not surface.serving:
            return {"running": False, "address": "", "message": str(message) if surface is None else tr("监听已停止"),
                    "devices": []}
        view = {"running": True, "address": f"{surface.host}:{surface.port}", "message": "", "devices": []}
        if isinstance(surface, LanSurface):
            try:
                view["devices"] = surface.list_devices()
            except RuntimeError as error:
                view["message"] = str(error)
        return view

    def _relay_view(self, name: str) -> dict[str, Any]:
        relays = self.console.relays
        forward = relays.forwards.get(name)
        if forward is not None:
            state = "connected" if forward.ready.is_set() else "connecting"
        elif name in relays.errors:
            state = "error"
        elif not relays.enabled(name):
            state = "disabled"
        elif relays.paused:
            state = "paused"
        else:
            state = "idle"
        devices = self._listener_view(forward.web, "")["devices"] if forward is not None else []
        return {"name": name, "address": relays.addresses.get(name, ""), "enabled": relays.enabled(name),
                "state": state, "message": relays.state(name), "devices": devices}

    def _sessions(self) -> dict[str, Any]:
        surfaces = self._surfaces()
        if not surfaces:
            raise ManageError("unavailable", tr("没有可用的入口，无法读取会话。"))
        payload = surfaces[0].sessions_payload()
        items = sorted(payload["sessions"], key=lambda view: (presence_only(view), -view["opened_at"]))
        return {
            "connected": payload["connected"],
            "total": len(items),
            "sessions": [{
                "agent_id": view["agent_id"],
                "label": view["label"][:_MAX_TEXT],
                "project": view["project_id"][:_MAX_TEXT],
                "activity": activity_text(view),
                "controllable": not presence_only(view),
            } for view in items[:_MAX_SESSIONS]],
        }

    def _web_sign_in(self) -> dict[str, str]:
        if self.console.web is None or not self.console.web.serving:
            raise ManageError("unavailable", tr("本机 Web 未运行。"))
        return {"url": self.console.web.issue_sign_in()}

    # Gateways and devices ----------------------------------------------

    def _relay_connect(self, client: socket.socket, params: dict) -> dict[str, Any]:
        name = _text(params, "name")
        self.console.relays.connect(name)
        return self._relay_view(name)

    def _relay_disable(self, client: socket.socket, params: dict) -> dict[str, Any]:
        name = _text(params, "name")
        self.console.relays.disable(name)
        return self._relay_view(name)

    def _relay_add(self, client: socket.socket, params: dict) -> dict[str, Any]:
        return self._relay_view(self.console.relays.add(_text(params, "invitation")))

    def _relay_remove(self, client: socket.socket, params: dict) -> dict[str, Any]:
        self.console.relays.remove(_text(params, "name"))
        return {}

    def _remote_pause(self, client: socket.socket, params: dict) -> dict[str, Any]:
        self.remote_changed = True
        self.console.pause()
        return {}

    def _remote_resume(self, client: socket.socket, params: dict) -> dict[str, Any]:
        self.remote_changed = True
        self.console.resume()
        return {}

    def _listener(self, params: dict, *, reachable: bool = False) -> LanSurface:
        if _text(params, "target") == "lan":
            if self.console.lan is not None:
                return self.console.lan
            raise ManageError("unavailable", tr("局域网入口未运行。"))
        if params["target"] != "relay":
            raise ManageError("invalid_request", tr("请求无效。"))
        forward = self.console.relays.forwards.get(_text(params, "name"))
        if forward is None or reachable and not forward.ready.is_set():
            raise ManageError("unavailable", tr("网关未连接，连接后可配对。"))
        return forward.web

    def _pair_issue(self, client: socket.socket, params: dict) -> dict[str, Any]:
        listener = self._listener(params, reachable=True)
        self._clear(client)
        offer = self.clients[client] = _Offer(listener)
        host, port = listener.pairing_address
        return {"uri": offer.uri, "address": f"{host}:{port}", "expires_in": PAIR_CODE_LIFETIME_SECONDS,
                "expires_at": int((time.time() + PAIR_CODE_LIFETIME_SECONDS) * 1000)}

    def _pair_status(self, client: socket.socket, params: dict) -> dict[str, str]:
        offer = self.clients.get(client)
        return {"state": "inactive" if offer is None else offer.state()}

    def _pair_clear(self, client: socket.socket, params: dict) -> dict[str, Any]:
        self._clear(client)
        return {}

    def _device_revoke(self, client: socket.socket, params: dict) -> dict[str, bool]:
        return {"revoked": self._listener(params).revoke(_text(params, "device_id"))}

    # Working directories -----------------------------------------------

    def _root_add(self, client: socket.socket, params: dict) -> dict[str, Any]:
        self.console.directories.add(Path(_text(params, "path")))
        self.roots_changed = True
        return {}

    def _root_remove(self, client: socket.socket, params: dict) -> dict[str, Any]:
        name = _text(params, "name")
        root = self.console.directories.roots.get(name)
        # The key ties the removal to the directory the user saw.
        if root is None or f"{root.device}:{root.inode}" != _text(params, "key"):
            raise ManageError("stale", tr("目录列表已变更，请重新选择。"))
        self.console.directories.remove(name, root)
        self.roots_changed = True
        return {}

    def _stop(self, client: socket.socket, params: dict) -> dict[str, Any]:
        self.stopping = True
        return {}
