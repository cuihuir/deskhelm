"""A reattachable connection menu for Web, Android LAN and the public relay."""

from __future__ import annotations

import argparse
from contextlib import ExitStack
from deskhelm_protocol.language import Later, tr
import errno
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

from deskhelm_protocol.paths import default_socket_path
from deskhelm_web.directories import Directory, LaunchDirectories, launch_arguments
from deskhelm_web.http import default_web_token_path, load_web_token, normalize_web_port
from deskhelm_web.lan import LanSurface
from deskhelm_web.preferences import load_web_port, save_preference, web_port_path
from deskhelm_web.server import WebSurface

from . import discovery
from .pair import DeviceMenu, PAIR_ACTIONS, PairingView, menu, start_lan
from .serve_relays import RelayMenu
from .serve_roots import RootMenu

_PAGES = {"1": "web", "2": "lan", "3": "relays"}
_PAGE_LABELS = (tr("Web 总览"), tr("局域网配对"), tr("公网网关"))
_PAIR_CONTROLS = menu(*_PAGE_LABELS, *PAIR_ACTIONS)
_ERRORS = (OSError, RuntimeError, ValueError)


_PORT_IN_USE = Later("端口已占用，请退出原服务后再启动")


def _failure(error: Exception) -> str | Later:
    # Avoid printing paths from an SSH identity or a local credentials file.
    if isinstance(error, OSError):
        if error.errno == errno.EADDRINUSE:
            return _PORT_IN_USE
        return error.strerror or "I/O error"
    return str(error)


class _Console:
    def __init__(self) -> None:
        self.web: WebSurface | None = None
        self.lan: LanSurface | None = None
        self.relays: RelayMenu | None = None
        self.relay_state = ""
        self.status = {"web": Later("未启动"), "lan": Later("已跳过")}
        self.page = "web"
        self.qr: PairingView | None = None
        self.devices: DeviceMenu | None = None
        self.screen: tuple[os.terminal_size, bool] | None = None
        self.directories: RootMenu | None = None
        self.editing = False
        self.default_bridge = False
        self.args = argparse.Namespace()
        self.pause_path = Path()
        self.paused = False

    def start(self, args: argparse.Namespace, stack: ExitStack) -> None:
        path = args.socket
        self.args = args
        self.pause_path = web_port_path(path).with_name("remote-paused")
        # Any entry of that name keeps remote access off, readable or not.
        self.paused = os.path.lexists(self.pause_path)
        self.default_bridge = path == default_socket_path()
        self.directories = RootMenu(path, args.launch_project, args.launch_root, self._apply_roots)
        if getattr(args, "lan_error", ""):
            self.status["lan"] = args.lan_error
        stack.callback(self._close_lan)
        if self.paused:
            self._close_lan()
        else:
            self._start_lan()

        try:
            port = load_web_port(web_port_path(path)) if args.web_port is None else args.web_port
            web = WebSurface(path, host="127.0.0.1", port=port, access_token=load_web_token(default_web_token_path()),
                             launch_projects=args.launch_project, launch_roots=args.launch_root)
            try:
                web.start()
            except BaseException:
                web.close()
                raise
            stack.callback(web.close)
            self.web = web
            self.status["web"] = f"http://{web.host}:{web.port}/?token={web.access_token}"
        except _ERRORS as error:
            self.status["web"] = _failure(error)

        self.relays = RelayMenu(path, skip=args.no_relay, failure=_failure,
                                create=lambda host, port: self._public(args, host, port))
        stack.callback(self.relays.close)
        self.relays.paused = self.paused
        self.relays.start()
        if not self.directories.explicit and self.directories.roots:
            self._apply_roots(self.directories.roots)

    def _start_lan(self) -> None:
        args = self.args
        if args.no_lan:
            return
        try:
            self.lan = start_lan(args.socket, args.host, args.lan_port, args.launch_project, args.launch_root,
                                 remember=getattr(args, "remember_host", False))
            if self.lan is not None:
                args.remember_host = False
                self.status["lan"] = f"{self.lan.host}:{self.lan.port}"
        except _ERRORS as error:
            self.status["lan"] = _failure(error)

    def _close_lan(self) -> None:
        lan, self.lan = self.lan, None
        if not self.args.no_lan:
            self.status["lan"] = Later("已暂停")
        if lan is not None:
            lan.close()

    def pause(self) -> None:
        """Close every remote listener and its streams. Pairings and choices stay (ADR 0078)."""
        if self.paused:
            return
        self.paused = True
        if self.page in ("lan", "relay"):
            self.detach()
        try:
            self._close_lan()
        finally:
            self.relays.pause()
        try:
            save_preference(self.pause_path, "paused")
        except OSError:
            raise RuntimeError(tr("远程访问已暂停，但未能保存。重新启动连接服务后会恢复。")) from None

    def resume(self) -> None:
        if not self.paused:
            return
        self.pause_path.unlink(missing_ok=True)
        self.paused = False
        self._start_lan()
        if self.lan is not None and not self.directories.explicit and self.directories.roots:
            self.lan.replace_launch_roots(self.directories.roots)
        self.relays.resume()

    def _apply_roots(self, roots: dict[str, Directory]) -> None:
        public = [forward.web for forward in self.relays.forwards.values()] if self.relays else []
        for surface in (self.web, self.lan, *public):
            if surface is not None:
                surface.replace_launch_roots(roots)

    def _public(self, args: argparse.Namespace, host: str, port: int) -> LanSurface:
        public = LanSurface(args.socket, host=host, port=port, public=True,
                            launch_projects=args.launch_project, launch_roots=args.launch_root)
        if not self.directories.explicit and self.directories.roots:
            public.replace_launch_roots(self.directories.roots)
        return public

    def _listener(self) -> LanSurface | None:
        if self.page == "lan":
            return self.lan
        if self.page == "relay" and self.relays is not None:
            return self.relays.listener()
        return None

    def _show(self) -> None:
        listener = self._listener()
        if self.page in ("relay", "relays") and listener is None and self.relays is not None:
            # A gateway that dropped its connection shows its state, not a dead QR.
            self.page = "relays"
            self.relays.show()
        elif listener is None:
            print("\033[2J\033[H" + tr("DeskHelm  ·  连接管理\n"))
            if self.default_bridge:
                status = tr("运行中") if discovery.running() else tr("未响应，重新运行 deskhelm 可恢复")
                print(tr("本机会话发现  {status}\n", status=status))
            print(tr("Web 登录链接") if self.web is not None else tr("Web 状态"))
            print(self.status["web"], end="\n\n")
            print(tr("  1  Web 总览"))
            print(tr("  2  局域网配对（{lan}）", lan=self.status['lan']))
            print(tr("  3  公网网关（{state}）", state=self.relays.summary() if self.relays else tr("已跳过")))
            print(tr("     已认证用户可将支持切换的 Codex 或受管 Claude 会话设为完全访问，不受工作目录授权限制。"))
            count = len(self.directories.roots) if self.directories else 0
            print(tr("  7  工作目录（已授权 {n} 个）", n=count) if count else tr("  7  工作目录（未授权，选择后可新建会话）"))
            if count:
                print(tr("     已认证用户可新建完全访问的 Codex 或受管 Claude，操作范围不限于授权目录。"))
            print(tr("  8  恢复远程访问（已暂停，手机无法连接）") if self.paused else tr("  8  暂停远程访问，断开所有手机"))
            print(tr("  0  收起菜单，保持服务运行"))
            print(tr("  q  退出并停止连接服务"))
            if self.directories and self.directories.notice:
                print(self.directories.notice)
            faults = (*self.status.values(), *(self.relays.errors.values() if self.relays else ()))
            if any(value is _PORT_IN_USE or "already running" in str(value) for value in faults):
                print(tr("旧版或单独运行的入口请先在原终端退出，再用 q 停止本次服务并重新启动。"))
            print(tr("\n输入编号后按回车。随时运行 deskhelm 回到这里。"))
        else:
            label = tr("局域网") if self.page == "lan" else tr("公网")
            self.qr = PairingView(listener, label, _PAIR_CONTROLS, screen=self.screen)
        print("> ", end="", flush=True)

    @property
    def in_submenu(self) -> bool:
        return self.devices is not None or self.editing or self.page == "relays"

    def detach(self) -> None:
        self.editing = False
        if self.directories is not None:
            self.directories.reset()
        self._close_qr()
        self.devices = None
        self.page = "web"

    def _close_qr(self) -> None:
        if self.qr is not None:
            self.qr.close()
            self.qr = None

    def replace_roots(self) -> None:
        """Another view changed the grants: drop a confirmation made on the old list."""
        if self.editing and self.directories is not None:
            self.directories.reset()
            self.directories.show()
            print("> ", end="", flush=True)
        elif self.page == "web":
            self._switch("web")

    def replace_remote(self) -> None:
        """Another view paused or resumed remote access."""
        if not self.in_submenu:
            self._switch(self.page)

    def _switch(self, page: str) -> None:
        self.detach()
        self.page = page
        self._show()

    def _command(self, command: str) -> None:
        listener = self._listener()
        if self.editing and self.directories is not None:
            if self.directories.finished(command):
                self._switch("web")
                return
        elif self.devices is not None:
            if self.devices.finished(command):
                self._switch(self.page)
                return
        elif self.page == "relays" and self.relays is not None:
            action = self.relays.finished(command)
            if action:
                self._switch("relay" if action == "pair" else "web")
                return
        elif command == "7" and self.directories is not None:
            self.detach()
            self.editing = True
            self.directories.show()
        elif command == "8" and self.relays is not None:
            self.detach()
            try:
                self.resume() if self.paused else self.pause()
            finally:
                self._show()
            return
        elif command in _PAGES or not command:
            if command == "3" and self.relays is not None:
                self.relays.selected = None
            self._switch(_PAGES.get(command, self.page))
            return
        elif listener is not None and command == "6":
            self._switch(self.page)
            return
        elif listener is not None and command == "5":
            self._close_qr()
            self.devices = DeviceMenu(listener)
        elif self.qr is not None and command == "4":
            self.qr.show_link()
        else:
            print(tr("请输入菜单中的编号。"))
        print("> ", end="", flush=True)

    def tick(self) -> None:
        if self.relays is not None:
            state = json.dumps([self.relays.state(name) for name in self.relays.launchers])
            if state != self.relay_state:
                self.relay_state = state
                lost = self.page == "relay" and self.relays.listener() is None
                if lost or self.page == "relays" or (not self.in_submenu and self.qr is None):
                    self._switch(self.page)
        if self.qr is not None:
            self.qr.update()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="deskhelm", description="Start the local Bridge and session discovery, then open or reopen "
        "Web, Android LAN and the enabled public gateways. A custom socket starts only its own Bridge. "
        "Use 3 to enable, disable or pair gateways, 7 to manage shared working directories, 8 to pause or resume remote access, 0 to detach, q to stop. "
        "Explicit grants override saved directories for this run.")
    parser.add_argument("--socket", type=Path, default=default_socket_path(), help="Bridge socket")
    parser.add_argument("--web-port", type=int, help="override the saved loopback Web port")
    parser.add_argument("--lan-port", type=int, help="LAN HTTPS port (default 8767)")
    lan = parser.add_mutually_exclusive_group()
    lan.add_argument("--host", help="Wi-Fi or Ethernet IPv4 for LAN only (override the saved choice)")
    lan.add_argument("--no-lan", action="store_true", help="skip Android LAN pairing")
    parser.add_argument("--no-relay", action="store_true", help="connect no public gateway for this run")
    launch_arguments(parser)
    args = parser.parse_args(argv)
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        parser.error("open an interactive terminal for the sign-in link and pairing codes")
    if not args.socket.is_absolute():
        parser.error("--socket must be absolute")
    try:
        LaunchDirectories(args.launch_project, args.launch_root)
        options = {k: v for k, v in vars(args).items()
                   if k != "socket" and v is not None and v is not False and v != []}
        args.options = sha256(json.dumps(options, sort_keys=True).encode()).hexdigest() if options else ""
        args.lan_port = normalize_web_port(args.lan_port if args.lan_port is not None else 8767)
        if args.web_port is not None:
            normalize_web_port(args.web_port)
        from .serve_control import connect

        return connect(args)
    except (EOFError, KeyboardInterrupt):
        pass
    except _ERRORS as error:
        print(f"deskhelm: {_failure(error)}", file=sys.stderr)
        return 1
    return 0
