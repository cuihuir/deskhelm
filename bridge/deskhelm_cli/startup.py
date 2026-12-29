"""Opt-in login startup for the local Bridge and native session discovery."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import stat
import subprocess
import sys

from . import discovery
from deskhelm_protocol.language import tr


_NAME = "deskhelm.service"
# The background command starts both daemons and waits for their readiness.
# Keep the login job active after that command exits. No network listeners.
_UNIT = """[Unit]
Description=Start DeskHelm Bridge and native session discovery

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=%h/.local/bin/deskhelm --background

[Install]
WantedBy=default.target
"""


def _unit_path() -> Path:
    config = Path(os.environ.get("XDG_CONFIG_HOME", ""))
    if not config.is_absolute():
        config = Path.home() / ".config"
    return config / "systemd" / "user" / _NAME


def _systemctl(*args: str) -> str:
    result = subprocess.run(
        ["systemctl", "--user", *args], stdin=subprocess.DEVNULL,
        capture_output=True, text=True, timeout=20,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or tr("无法管理 systemd 用户服务。"))
    return result.stdout.strip()


def enabled() -> bool:
    """Whether login startup is on. Raises where systemd cannot tell."""
    return _systemctl("show", _NAME, "--property=UnitFileState", "--value") == "enabled"


def _configure(enable: bool) -> None:
    path = _unit_path()
    try:
        info = path.lstat()
    except FileNotFoundError:
        if not enable:
            print(tr("未创建 DeskHelm 登录自启服务。"))
            return
        info = None
    if info is not None and (
        not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
        or info.st_size != len(_UNIT) or path.read_bytes() != _UNIT.encode()
    ):
        raise RuntimeError(tr("{path} 已有其他配置，未改动。", path=path))

    # Check the user manager before writing a file or shadowing an existing unit.
    fragment = _systemctl("show", _NAME, "--property=FragmentPath", "--value")
    if fragment and Path(fragment) != path:
        raise RuntimeError(tr("systemd 已从其他位置加载 {unit}，未改动。", unit=_NAME))
    if not enable:
        _systemctl("disable", _NAME)
        print(tr("已关闭登录自启，当前服务和 Agent 会话继续运行。"))
        return
    launcher = Path.home() / ".local/bin/deskhelm"
    if not launcher.is_file() or not os.access(launcher, os.X_OK):
        raise RuntimeError(tr("请先安装 DeskHelm 到 ~/.local/bin，再运行 deskhelm init。"))
    if info is None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as unit:
            unit.write(_UNIT)
    _systemctl("enable", "--now", _NAME)
    # An already-active login job is not run again by systemd, even if the
    # user has since called deskhelm stop. Recheck both daemons under the lock.
    if discovery.manage(quiet=True):
        raise RuntimeError(tr("已启用登录自启，但本机服务未就绪。"))
    print(tr("已启用登录自启，本机 Bridge 和会话发现服务已启动。"))


def configure(autostart: bool | None) -> int:
    if autostart is None:
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            print(tr("未更改登录自启。可运行 deskhelm init --autostart 启用。"))
            return 0
        print(tr("DeskHelm 本机服务 · Bridge 和会话发现"))
        print(tr("登录自启不会开放 Web、局域网或公网中继。"))
        print(tr("  1  启用登录自启并立即启动"))
        print(tr("  2  关闭登录自启，保留当前服务"))
        print(tr("  0  保持现状（默认）"))
        while True:
            try:
                choice = input("> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return 0
            if choice in ("", "0", "q"):
                return 0
            if choice in ("1", "2"):
                autostart = choice == "1"
                break
            print(tr("请输入 1、2 或 0。"))
    try:
        _configure(autostart)
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        print(tr("deskhelm: 登录自启设置失败：{error}\n可运行 deskhelm 手动启动。", error=error), file=sys.stderr)
        return 1
    return 0


def add_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--autostart", action=argparse.BooleanOptionalAction,
                        help="enable or disable local services at login with systemd --user")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="deskhelm init",
        description="Configure optional login startup for the local Bridge and session discovery.")
    add_option(parser)
    return configure(parser.parse_args(argv).autostart)
