"""One foreground terminal for the browser, LAN and optional public relay."""

from __future__ import annotations

import argparse
from contextlib import ExitStack
import errno
from pathlib import Path
import select
import sys
from threading import Event, Thread

from deskhelm_host.bridge_process import ensure_bridge
from deskhelm_protocol.paths import default_socket_path
from deskhelm_web.directories import LaunchDirectories, launch_arguments
from deskhelm_web.http import default_web_token_path, load_web_token, normalize_web_port
from deskhelm_web.lan import LanSurface
from deskhelm_web.preferences import load_web_port, web_port_path
from deskhelm_web.server import WebSurface

from .link import SshTunnel, _MAX_RETRY_SECONDS, _POLL_SECONDS, _stop_signals, saved_relay
from .pair import DeviceMenu, PAIR_ACTIONS, PairingView, _pairing_screen, menu, start_lan

_PAGES = {"1": "web", "2": "lan", "3": "relay"}
_PAGE_LABELS = ("Web 总览", "局域网配对", "公网配对")
_CONTROLS = menu(*_PAGE_LABELS)
_PAIR_CONTROLS = menu(*_PAGE_LABELS, *PAIR_ACTIONS)
_ERRORS = (OSError, RuntimeError, ValueError)


def _failure(error: Exception) -> str:
    # Avoid printing paths from an SSH identity or a local credentials file.
    if isinstance(error, OSError):
        if error.errno == errno.EADDRINUSE:
            return "端口已占用，请退出原服务后再启动"
        return error.strerror or "I/O error"
    return str(error)


class _Forward:
    """Keep a slow SSH handshake or reconnect off the terminal input path."""

    def __init__(self, web: LanSurface, tunnel: SshTunnel) -> None:
        self.web = web
        self.tunnel = tunnel
        self.stop = Event()
        self.ready = Event()
        self.status = "正在连接"
        self.worker = Thread(target=self._run, name="deskhelm-relay")
        self.worker.start()

    def _run(self) -> None:
        delay = 1
        while not self.stop.is_set():
            try:
                connected = self.tunnel.connect(self.stop)
            except OSError:
                connected = False
            if connected:
                delay = 1
                self.ready.set()
                while self.tunnel.connected and not self.stop.wait(_POLL_SECONDS):
                    pass
                self.ready.clear()
                self.web.clear_pairing()
            self.status = f"未连接，{delay} 秒后重试"
            if self.stop.wait(delay):
                return
            delay = min(delay * 2, _MAX_RETRY_SECONDS)
            self.status = "正在重连"

    def close(self) -> None:
        self.stop.set()
        self.worker.join()
        self.tunnel.close()


class _Console:
    def __init__(self) -> None:
        self.web: WebSurface | None = None
        self.lan: LanSurface | None = None
        self.forward: _Forward | None = None
        self.status = {"web": "未启动", "lan": "已跳过", "relay": "已跳过"}
        self.page = "web"
        self.qr: PairingView | None = None
        self.devices: DeviceMenu | None = None

    def start(self, args: argparse.Namespace, stack: ExitStack) -> None:
        path = args.socket
        if not args.no_lan:
            try:
                self.lan = start_lan(path, args.host, args.lan_port, args.launch_project, args.launch_root)
                if self.lan is not None:
                    stack.callback(self.lan.close)
                    self.status["lan"] = f"{self.lan.host}:{self.lan.port}"
            except _ERRORS as error:
                self.status["lan"] = _failure(error)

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

        if args.no_relay:
            return
        try:
            config = saved_relay()
            if config is None:
                self.status["relay"] = "尚未配置"
                return
            public = LanSurface(path, host=config.relay, port=config.port, public=True,
                                launch_projects=args.launch_project, launch_roots=args.launch_root)
            with ExitStack() as relay:
                public.start()
                relay.callback(public.close)
                tunnel = SshTunnel(config.relay, config.ssh_port, config.port, public.port,
                                   Path(config.identity), Path(config.known_hosts))
                self.forward = _Forward(public, tunnel)
                relay.callback(self.forward.close)
                stack.enter_context(relay.pop_all())
        except _ERRORS as error:
            self.status["relay"] = _failure(error)

    def _listener(self) -> LanSurface | None:
        if self.page == "lan":
            return self.lan
        if self.page == "relay" and self.forward is not None:
            return self.forward.web
        return None

    def _show(self) -> None:
        listener = self._listener()
        if listener is None or (self.page == "relay" and self.forward is not None and not self.forward.ready.is_set()):
            print("\033[2J\033[HDeskHelm  ·  连接管理\n")
            print("Web 登录链接" if self.web is not None else "Web 状态")
            print(self.status["web"], end="\n\n")
            print(menu(_PAGE_LABELS[0], f"{_PAGE_LABELS[1]}（{self.status['lan']}）",
                       f"{_PAGE_LABELS[2]}（{self.status['relay']}）"))
            print("\n输入编号后按回车。")
        else:
            label = "局域网" if self.page == "lan" else "公网"
            self.qr = PairingView(listener, label, _PAIR_CONTROLS)
        print("> ", end="", flush=True)

    def _switch(self, page: str) -> None:
        previous = self._listener()
        if previous is not None:
            previous.clear_pairing()
        self.qr = None
        self.devices = None
        self.page = page
        self._show()

    def _command(self, command: str) -> None:
        listener = self._listener()
        if self.devices is not None:
            if self.devices.finished(command):
                self._switch(self.page)
                return
        elif command in _PAGES or not command:
            self._switch(_PAGES.get(command, self.page))
            return
        elif listener is not None and command == "6":
            self._switch(self.page)
            return
        elif listener is not None and command == "5":
            listener.clear_pairing()
            self.qr = None
            self.devices = DeviceMenu(listener)
        elif self.qr is not None and command == "4":
            self.qr.show_link()
        else:
            print(_PAIR_CONTROLS if listener is not None else _CONTROLS)
        print("> ", end="", flush=True)

    def run(self, stop: Event) -> None:
        if self.forward is not None:
            self.status["relay"] = self.forward.status
        self._show()
        while not stop.is_set():
            if self.forward is not None:
                status = "已连接" if self.forward.ready.is_set() else self.forward.status
                if status != self.status["relay"]:
                    self.status["relay"] = status
                    if self.devices is None and (self.page != "lan" or self.lan is None):
                        self._switch(self.page)
            if self.qr is not None:
                self.qr.update()
            if not select.select([sys.stdin], [], [], _POLL_SECONDS)[0]:
                continue
            command = input().strip()
            if command == "q":
                return
            try:
                self._command(command)
            except _ERRORS as error:
                print(_failure(error))
                print("> ", end="", flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="deskhelm serve", description="Start local Web, Android LAN and the configured public relay. "
        "Directory grants apply to every enabled listener.")
    parser.add_argument("--socket", type=Path, default=default_socket_path(), help="Bridge socket")
    parser.add_argument("--web-port", type=int, help="override the saved loopback Web port")
    parser.add_argument("--lan-port", type=int, default=8767, help="LAN HTTPS port (default 8767)")
    lan = parser.add_mutually_exclusive_group()
    lan.add_argument("--host", help="Wi-Fi or Ethernet IPv4 for LAN only (override the saved choice)")
    lan.add_argument("--no-lan", action="store_true", help="skip Android LAN pairing")
    parser.add_argument("--no-relay", action="store_true", help="skip the saved public relay")
    launch_arguments(parser)
    args = parser.parse_args(argv)
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        parser.error("open an interactive terminal for the sign-in link and pairing codes")
    if not args.socket.is_absolute():
        parser.error("--socket must be absolute")
    try:
        LaunchDirectories(args.launch_project, args.launch_root)
        normalize_web_port(args.lan_port)
        if args.web_port is not None:
            normalize_web_port(args.web_port)
        ensure_bridge(args.socket)
        with ExitStack() as stack:
            console = _Console()
            console.start(args, stack)
            if console.web is None and console.lan is None and console.forward is None:
                for name, reason in console.status.items():
                    print(f"deskhelm serve: {name}: {reason}", file=sys.stderr)
                return 1
            with _stop_signals() as stop, _pairing_screen():
                console.run(stop)
    except (EOFError, KeyboardInterrupt):
        pass
    except _ERRORS as error:
        print(f"deskhelm serve: {_failure(error)}", file=sys.stderr)
        return 1
    return 0
