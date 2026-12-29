"""Edit DeskHelm's local settings in an interactive terminal."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from deskhelm_protocol.paths import default_socket_path
from deskhelm_web.http import normalize_web_port
from deskhelm_web.preferences import load_web_port, save_web_port, web_port_path
from deskhelm_protocol.language import tr


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="deskhelm settings", description="Edit DeskHelm settings for a Bridge.")
    parser.add_argument("--socket", type=Path, help="Bridge whose DeskHelm settings to edit")
    args = parser.parse_args(argv)
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("deskhelm settings: needs an interactive terminal", file=sys.stderr)
        return 2

    try:
        socket_path = (args.socket or default_socket_path()).resolve()
        path = web_port_path(socket_path)
        saved = load_web_port(path)
    except (OSError, RuntimeError, ValueError) as error:
        print(f"deskhelm settings: {error}", file=sys.stderr)
        return 1

    print(tr("DeskHelm 设置"))
    print(f"Bridge {str(socket_path)!r}")
    print(tr("下次对这个 Bridge 运行 deskhelm web 时使用已保存的端口。--port 可覆盖。"))
    draft = saved
    try:
        while True:
            port_status = str(saved) if draft == saved else tr("已保存 {saved}　待保存 {draft}", saved=saved, draft=draft)
            print(tr("\n网页端口　{port_status}", port_status=port_status))
            action = input(tr("e 修改 · s 保存 · q 退出 > ")).strip().lower()
            if action == "q":
                break
            if action == "e":
                value = input(tr("网页端口（1–65535，0 自动分配，回车返回）> ")).strip()
                if not value:
                    continue
                try:
                    draft = normalize_web_port(int(value))
                except ValueError:
                    print(tr("请输入 0 到 65535 的整数。"))
            elif action == "s":
                if draft == saved:
                    print(tr("没有待保存的修改。"))
                    continue
                try:
                    save_web_port(path, draft)
                except OSError as error:
                    print(tr("保存失败：{error}", error=error), file=sys.stderr)
                    continue
                saved = draft
                print(tr("已保存。"))
            else:
                print(tr("请输入 e、s 或 q。"))
    except (EOFError, KeyboardInterrupt):
        print()
    if draft != saved:
        print(tr("已放弃未保存的修改。"))
    return 0
