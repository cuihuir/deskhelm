"""Windows Web, Bridge and Codex host."""
import argparse
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path
import shutil
import subprocess
import sys
import time
import webbrowser
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / "bridge"), str(ROOT / "adapters/codex")]

from deskhelm_codex_adapter import detect_codex_version
from deskhelm_codex_adapter.driver import CodexSession
from deskhelm_core.server import BridgeServer
from deskhelm_host.link import BridgeLink
from deskhelm_host.simulate import DemoSession
from deskhelm_protocol import ApprovalOverflow, SessionKey
from deskhelm_protocol.local import LocalEndpoint
from deskhelm_web.server import WebSurface
from windows_sessions import StdioTransport


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--project", type=Path)
    parser.add_argument("--codex", default="codex.exe")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--resume", type=UUID)
    mode.add_argument("--fork", type=UUID)
    parser.add_argument("--tray", action="store_true")
    parser.add_argument("--silent", action="store_true")
    parser.add_argument("--pair", action="store_true")
    args = parser.parse_args()
    if (args.resume or args.fork) and not args.project:
        parser.error("--resume / --fork requires --project with the original project directory")
    project = (args.project or ROOT).resolve()
    if not project.is_dir():
        parser.error("Project directory not found")
    if args.tray:
        import win32api
        import win32event
        from windows_tray import Tray
        activation = win32event.CreateEvent(None, False, False, r"Local\DeskHelm.Windows.Activate")
        if win32api.GetLastError() == 183:
            if not args.silent:
                win32event.SetEvent(activation)
            return

    exe = None
    if not args.demo:
        exe = shutil.which(args.codex)
        if not exe and args.codex == "codex.exe":
            location = subprocess.check_output([
                "powershell.exe", "-NoProfile", "-Command", "(Get-AppxPackage OpenAI.Codex).InstallLocation"
            ], text=True, creationflags=subprocess.CREATE_NO_WINDOW).strip()
            if location:
                exe = shutil.which(str(Path(location) / "app/resources/codex.exe"))
        if not exe:
            raise RuntimeError("未找到 codex.exe，请检查 Codex 桌面应用或 PATH。")
        version = detect_codex_version(exe)

    endpoint = LocalEndpoint()
    bridge = BridgeServer(endpoint)
    web = WebSurface(endpoint, host="127.0.0.1", port=0)
    with ExitStack() as stack:
        bridge.start()
        stack.callback(bridge.close)
        web.start()
        stack.callback(web.close)
        hosts = {}

        def attach(cwd, thread_id="", fork=False):
            if not fork and thread_id in hosts:
                raise ValueError("该会话已在网页和手机会话列表中。")
            if not cwd.is_dir():
                raise ValueError(f"工作目录不存在：{cwd}")
            if args.demo:
                key = SessionKey("simulate", "demo", "simulate")
                driver = DemoSession()
            else:
                key = SessionKey("codex", uuid4().hex if fork or not thread_id else thread_id, cwd.name or "windows")
                driver = CodexSession(
                    key, socket_path=cwd / "stdio", runtime_version=version,
                    transport_factory=lambda: StdioTransport(exe, cwd), start_cwd=cwd,
                    thread_id="" if fork else thread_id, fork_from=thread_id if fork else "",
                )
                driver.capabilities = replace(
                    driver.capabilities, prompt_attachment=False, approval_overflow=ApprovalOverflow.DECLINE,
                )
            link = BridgeLink(endpoint, key, driver, client_id="windows-" + key.session_id)
            with ExitStack() as session:
                link.start()
                session.callback(link.close)
                if not link.opened.wait(5):
                    raise RuntimeError("Bridge 连接失败。")
                session.callback(driver.close)
                driver.start(link.emit)
                deadline = time.monotonic() + 25
                while not driver.state().ready or web.client.console().sessions.get(key, {}).get("activity") in (None, "starting"):
                    if not args.demo and driver.setup_error:
                        if "active writer" in driver.setup_error:
                            raise RuntimeError("原会话仍被 Codex 占用。可点击「创建分支继续」，或等原客户端释放会话后重试。")
                        raise RuntimeError(f"Codex 接入失败：{driver.setup_error[:300]}")
                    if time.monotonic() > deadline:
                        raise RuntimeError("会话未就绪，请检查 Codex 状态和工作目录。")
                    time.sleep(0.1)
                identity = key.session_id if args.demo else driver.attached_thread_id()
                hosts[identity] = session.pop_all()
                stack.callback(hosts[identity].close)
            return key

        key = attach(project, str(args.resume or args.fork or ""), bool(args.fork))
        login = f"http://127.0.0.1:{web.port}/?token={web.access_token}"
        if args.check:
            from windows_check import check_web
            check_web(web, key, args.demo)
        elif args.tray:
            Tray(endpoint, exe, login, activation, attach, hosts).run(args.silent, args.pair)
        else:
            print(f"DeskHelm {key.agent_id} | {project}\n{login}\nCtrl+C to stop", flush=True)
            webbrowser.open(login)
            bridge.wait()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception as error:
        if "--tray" not in sys.argv:
            raise
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, str(error), "DeskHelm 启动失败", 16)
