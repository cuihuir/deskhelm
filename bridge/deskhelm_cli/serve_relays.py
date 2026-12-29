"""Saved public gateways: which ones connect with the menu, and their pages (ADR 0075)."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import ExitStack
from deskhelm_protocol.language import Later, language, tr
import json
from pathlib import Path
from threading import Event, Thread

from deskhelm_web.lan import LanSurface
from deskhelm_web.lan_credentials import _read_private
from deskhelm_web.preferences import save_preference, web_port_path

from . import relay_invite
from .features import missing
from .link import SshTunnel, _MAX_RETRY_SECONDS, _POLL_SECONDS, relay_launchers, saved_relay
from .pair import _number

_MAX_BYTES = 4096


class Forward:
    """Keep a slow SSH handshake or reconnect off the terminal input path."""

    def __init__(self, web: LanSurface, tunnel: SshTunnel | relay_invite.NativeTunnel) -> None:
        self.web = web
        self.tunnel = tunnel
        self.stop = Event()
        self.ready = Event()
        self.status = Later("正在连接")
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
            self.status = Later("{reason}，{delay} 秒后重试", reason=self.tunnel.reason or Later("未连接"), delay=delay)
            if self.stop.wait(delay):
                return
            delay = min(delay * 2, _MAX_RETRY_SECONDS)
            self.status = Later("正在重连")

    def close(self) -> None:
        self.stop.set()
        self.worker.join()
        self.tunnel.close()
        self.web.close()


def _load(path: Path) -> tuple[dict[str, bool], str]:
    try:
        saved = json.loads(_read_private(path, _MAX_BYTES))
        if not isinstance(saved, dict) or not all(type(value) is bool for value in saved.values()):
            raise ValueError
        return saved, ""
    except FileNotFoundError:
        return {}, ""
    except (OSError, ValueError, RecursionError):
        return {}, Later("无法安全读取网关选择，本次未自动连接公网。")


class RelayMenu:
    """Own the gateways' listeners. The key "" is the default gateway."""

    def __init__(self, socket: Path, *, skip: bool, create: Callable[[str, int], LanSurface],
                 failure: Callable[[Exception], str]) -> None:
        self.socket = socket
        self.path = web_port_path(socket).with_name("serve-relays.json")
        self.create = create
        self.failure = failure
        self.skip = skip
        self.forwards: dict[str, Forward] = {}
        self.errors: dict[str, str] = {}
        self.addresses: dict[str, str] = {}
        self.invites = "invites" not in missing()
        self.choices, self.notice = _load(self.path)
        self.unreadable = bool(self.notice)
        self.launchers = relay_invite.saved() if self.invites else relay_launchers()
        self.selected: str | None = None
        self.paused = False
        self.interrupted: set[str] = set()

    def enabled(self, name: str) -> bool:
        # Until the user chooses, only the default gateway connects by itself.
        return self.choices.get(name, not name and not self.unreadable)

    def start(self) -> None:
        if self.paused:
            return
        for name in self.launchers:
            if self.enabled(name) and (not self.skip or name in self.interrupted):
                self._connect(name)

    def pause(self) -> None:
        """Disconnect every gateway without changing which ones are enabled."""
        self.paused = True
        self.interrupted = set(self.forwards)
        self.errors.clear()
        self.close()

    def resume(self) -> None:
        self.paused = False
        self.start()
        self.interrupted.clear()

    def _connect(self, name: str) -> None:
        self.errors.pop(name, None)
        try:
            source = self.launchers[name]
            config = relay_invite.load(source) if self.invites else saved_relay(source)
            if config is None:
                raise RuntimeError(tr("网关配置已移除"))
            self.addresses[name] = f"{config.relay}:{config.port}"
            public = self.create(config.relay, config.port)
            with ExitStack() as opening:
                opening.callback(public.close)
                public.start()
                if isinstance(config, relay_invite.Invitation):
                    tunnel = relay_invite.NativeTunnel(config, public.port)
                else:
                    tunnel = SshTunnel(config.relay, config.ssh_port, config.port, public.port,
                                       Path(config.identity), Path(config.known_hosts))
                self.forwards[name] = Forward(public, tunnel)
                opening.pop_all()
        except (OSError, RuntimeError, ValueError) as error:
            self.errors[name] = self.failure(error)

    def _save(self, name: str, on: bool) -> None:
        choices = {key: self.enabled(key) for key in self.launchers} | {name: on}
        save_preference(self.path, json.dumps(choices))
        self.choices, self.notice, self.unreadable = choices, "", False

    def connect(self, name: str) -> None:
        """Enable a gateway, or try an enabled one again."""
        if name not in self.launchers:
            raise ValueError(tr("找不到这个网关，请刷新列表。"))
        if self.paused:
            raise ValueError(tr("远程访问已暂停，恢复后才能连接网关。"))
        forward = self.forwards.get(name)
        if forward is not None:
            if forward.ready.is_set():
                return
            del self.forwards[name]
            forward.close()
        if not self.enabled(name):
            self._save(name, True)
        self._connect(name)

    def add(self, text: str) -> str:
        """Keep a pasted invitation and connect it."""
        name = relay_invite.store(relay_invite.parse(text))
        self.launchers = relay_invite.saved()
        self._save(name, True)
        forward = self.forwards.pop(name, None)
        if forward is not None:
            forward.close()
        self.addresses.pop(name, None)
        if not self.paused:
            self._connect(name)
        return name

    def remove(self, name: str) -> None:
        """Forget a gateway and its key. Its phone pairings stay for a new invitation."""
        self.disable(name)
        relay_invite.remove(name)
        self.launchers = relay_invite.saved()
        self.addresses.pop(name, None)

    def disable(self, name: str) -> None:
        if name not in self.launchers:
            raise ValueError(tr("找不到这个网关，请刷新列表。"))
        self._save(name, False)
        self.errors.pop(name, None)
        forward = self.forwards.pop(name, None)
        if forward is not None:
            forward.close()

    def close(self) -> None:
        # Signal every worker first, so slow handshakes end together.
        for forward in self.forwards.values():
            forward.stop.set()
        with ExitStack() as closing:
            for forward in self.forwards.values():
                closing.callback(forward.close)
        self.forwards.clear()

    # Display -----------------------------------------------------------

    def state(self, name: str) -> str:
        forward = self.forwards.get(name)
        if forward is not None:
            return tr("已连接") if forward.ready.is_set() else str(forward.status)
        if name in self.errors:
            return str(self.errors[name])
        if not self.enabled(name):
            return tr("已停用")
        if self.paused:
            return tr("已暂停")
        return tr("本次已跳过") if self.skip else tr("未连接")

    def summary(self) -> str:
        if self.notice:
            return str(self.notice)
        if not self.launchers:
            return tr("尚未配置")
        on = [name for name in self.launchers if self.enabled(name) or name in self.forwards]
        return ("；" if language() == "zh" else "; ").join(f"{name or tr('默认')} {self.state(name)}" for name in on) or tr("{n} 个，均已停用", n=len(self.launchers))

    def listener(self) -> LanSurface | None:
        """The selected gateway's listener, while the phone can reach it."""
        forward = self.forwards.get(self.selected) if self.selected is not None else None
        return forward.web if forward is not None and forward.ready.is_set() else None

    def _title(self, name: str) -> str:
        address = self.addresses.get(name)
        return (name or tr("默认网关")) + (f"  {address}" if address else "")

    def show(self) -> None:
        print("\033[2J\033[H" + tr("DeskHelm  ·  公网网关\n"))
        if self.notice:
            print(self.notice, end="\n\n")
        name = self.selected
        if name is not None:
            print(f"{self._title(name)}  ·  {self.state(name)}\n")
            if name in self.forwards:
                if self.forwards[name].ready.is_set():
                    print(tr("  1  配对二维码"))
                print(tr("  2  停用，断开经此网关连接的手机"))
            elif self.paused:
                print(tr("  远程访问已暂停，返回后选 8 恢复。"))
                if self.enabled(name):
                    print(tr("  2  停用"))
            elif self.enabled(name):
                print(tr("  1  重试连接") if name in self.errors else tr("  1  连接"))
                print(tr("  2  停用"))
            else:
                print(tr("  1  启用，以后运行 deskhelm 时自动连接"))
        elif self.launchers:
            print(tr("输入编号，启用、停用或配对。已配对的手机无需重新扫码。\n"))
            for number, name in enumerate(self.launchers, 10):
                print(f" {number}  {self._title(name)}（{self.state(name)}）")
        else:
            print(tr("尚未配置网关。用 deskhelm relay setup USER@公网IPv4 部署。"))
        print(tr("  0  返回\n  q  停止服务"))

    def finished(self, command: str) -> str:
        """Handle one line. Return "back" to leave, "pair" to show the QR, or nothing."""
        name = self.selected
        if name is None:
            if command in ("", "0"):
                return "back"
            names = list(self.launchers)
            if _number(command, 99) and 10 <= int(command) < 10 + len(names):
                self.selected = names[int(command) - 10]
        elif command in ("", "0"):
            self.selected = None
        elif command == "1":
            if self.listener() is not None:
                return "pair"
            if name not in self.forwards and not self.paused:
                self.connect(name)
        elif command == "2" and (name in self.forwards or self.enabled(name)):
            self.disable(name)
        self.show()
        return ""
