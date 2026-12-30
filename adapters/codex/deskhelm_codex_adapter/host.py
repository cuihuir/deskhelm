"""Run one managed Codex TUI as a protocol v2 session host (ADR 0043, ADR 0033).

The host owns this directory's Codex app-server, the TUI approval proxy, and
the remote TUI inside the PTY relay with the two-press Ctrl-C guard. Its
Bridge connection is the session lease, so a Bridge restart leaves Codex
running; the session reopens when the Bridge returns.
"""

from __future__ import annotations

import os
from pathlib import Path
from queue import Empty, Queue
import re
import signal
import socket
import subprocess
import sys
import termios
import time
from typing import Any
from uuid import UUID, uuid4

from deskhelm_client import BridgeClient
from deskhelm_host.bridge_process import ensure_bridge
from deskhelm_host.exit import stop_by_signal
from deskhelm_host.link import BridgeLink
from deskhelm_protocol import ApprovalSupport, InputSupport, SessionKey
from deskhelm_protocol.paths import runtime_directory
from deskhelm_protocol.language import tr
from deskhelm_voice_host.launch import VOICE_ENVIRONMENT, voice_host_command

from .app_server import detect_codex_version
from .driver import CodexSession
from .tui_permissions import CodexLaunchPermissions
from .tui_proxy import CodexTuiProxy

START_TIMEOUT_SECONDS = 15.0
STOP_TIMEOUT_SECONDS = 5.0
OPEN_TIMEOUT_SECONDS = 10.0
VOICE_CHECK_SECONDS = 120.0
SANDBOXES = ("read-only", "workspace-write")
_RELAY = Path(__file__).resolve().parents[3] / "tools" / "run-with-pty.py"
_WORKLOAD_IDENTITY_MARKERS = frozenset({
    "OPENAI_FEDERATION_RULE_ID", "OPENAI_IDENTITY_TOKEN_FILE", "OPENAI_IDENTITY_TOKEN_SOURCE",
    "OPENAI_SPIFFE_AUDIENCE", "OPENAI_SPIFFE_ID",
})


class _Stopped(Exception):
    def __init__(self, signal_number: int) -> None:
        super().__init__(signal_number)
        self.signal_number = signal_number


def codex_sockets(digest: str) -> tuple[Path, Path]:
    """The app-server and TUI proxy sockets of one directory's Codex host.

    They differ from the v1 launcher's sockets, so both can run side by side.
    """
    root = runtime_directory()
    return root / f"codex-{digest}-app.sock", root / f"codex-{digest}-tui.sock"


def _uses_legacy_permission_flags(version: str) -> bool:
    # Older managed TUIs take their launch policy on argv. This selects a
    # spelling for that policy; it never decides whether a session can join.
    match = re.fullmatch(r"codex-cli (\d+)\.(\d+)\.\d+(?:[-+].+)?", version)
    return match is not None and tuple(map(int, match.groups())) < (0, 172)


def accepts_remote_tui_options(codex: str, *extra_options: str) -> bool:
    # Let the vendor parse the actual options in help mode, without opening a
    # thread, reading user input or relying on the wording of its help.
    try:
        probe = subprocess.run(
            [codex, "--remote", "unix:///dev/null", *extra_options, "--help"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            # The first run after an install reads the whole program from disk.
            timeout=START_TIMEOUT_SECONDS, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return probe.returncode == 0


def tui_command(
    codex: str, proxy_socket: Path, *, sandbox: str, yolo: bool, version: str = "",
    resume_thread_id: UUID | None = None,
) -> list[str]:
    command = [codex, "--remote", f"unix://{proxy_socket}"]
    if _uses_legacy_permission_flags(version):
        command.extend(("--yolo",) if yolo else ("--sandbox", sandbox, "--ask-for-approval", "on-request"))
    if resume_thread_id is not None:
        command.extend(("resume", str(resume_thread_id)))
    return command


def run_codex_host(
    *,
    cwd: Path,
    session: SessionKey,
    digest: str,
    socket_path: Path,
    client_id: str,
    codex: str = "codex",
    sandbox: str = "read-only",
    yolo: bool = False,
    voice: list[str] | None = None,
    session_id_prefix: str | None = None,
    start_bridge: bool = True,
    prepare_empty_thread: bool = False,
    resume_thread_id: UUID | None = None,
    native_launch: bool = False,
    native_args: tuple[str, ...] | None = None,
    native_resume: bool = False,
    native_model: str | None = None,
) -> int:
    """Run the Codex TUI and its Bridge session host in this terminal."""
    if sandbox not in SANDBOXES:
        raise ValueError(f"unknown Codex sandbox {sandbox!r}")
    if not _interactive_terminal():
        print("deskhelm host: codex needs an interactive terminal", file=sys.stderr)
        return 2
    try:
        version = detect_codex_version(codex)
    except (RuntimeError, ValueError) as error:
        if not native_launch:
            print(f"deskhelm host: {error}", file=sys.stderr)
            return 1
        version = "unknown"
    if native_launch:
        if native_args is None:
            native_args = () if resume_thread_id is None else ("resume", str(resume_thread_id))
            if yolo:
                native_args += ("--yolo",)
        if (resume_thread_id is not None or not _WORKLOAD_IDENTITY_MARKERS.isdisjoint(os.environ)
                or not accepts_remote_tui_options(codex, "--cd", ".")):
            print(tr("deskhelm: 这次启动无法接入，Codex 照常运行，手机和 Web 上显示为“仅发现”。"), file=sys.stderr)
            return _exec_native_codex(codex, native_args)
        # This invocation owns private sockets. An unrelated terminal in the
        # same directory can use a separate session without replacing these.
        digest = uuid4().hex[:16]
        client_id = f"deskhelm-host-codex-{digest}"
    app_socket, proxy_socket = codex_sockets(digest)
    if native_launch:
        # Codex needs an explicit directory to offer project trust in remote
        # mode and to filter the startup picker and --last to this project.
        tui_args = native_args or ()
        if yolo:
            tui_args = ("--model", native_model) if native_model is not None else ()
        tui = [codex, "--remote", f"unix://{proxy_socket}", "--cd", str(cwd), *tui_args]
    else:
        tui = tui_command(codex, proxy_socket, sandbox=sandbox, yolo=yolo, version=version,
                          resume_thread_id=resume_thread_id)
    for path in (app_socket, proxy_socket):
        if _accepts(path):
            print("deskhelm host: a Codex host already runs in this directory", file=sys.stderr)
            return 1
        path.unlink(missing_ok=True)
    if voice is not None and not check_voice(voice):
        # A missing microphone is found before the TUI takes the terminal.
        return 1

    proxy_factory = None
    native_proxy_factory = None
    native_resume_fallbacks: Queue[UUID] = Queue(maxsize=1)
    legacy_flags = _uses_legacy_permission_flags(version)
    managed_permissions = not native_launch and (resume_thread_id is not None or not legacy_flags)
    if managed_permissions:
        permissions = CodexLaunchPermissions(cwd, "danger-full-access" if yolo else sandbox,
                                             legacy_sandbox=legacy_flags)
        proxy_factory = lambda: CodexTuiProxy(
            proxy_socket, app_socket, launch_permissions=permissions,
            launch_thread_name=f"DeskHelm · {session.project_id}" if prepare_empty_thread else None,
        )
    if native_launch:
        # An explicit permission flag on the remote TUI disables native /resume.
        # Apply the requested policy to new threads on its original channel.
        native_permissions = CodexLaunchPermissions(cwd, "danger-full-access", native_defaults=True) if yolo else None
        native_proxy_factory = lambda callbacks: CodexTuiProxy(
            proxy_socket, app_socket, launch_permissions=native_permissions,
            native_callbacks=callbacks, native_workspace=cwd,
            fallback_startup_resume=native_resume_fallbacks.put_nowait if native_resume else None,
        )

    driver = CodexSession(
        session,
        socket_path=app_socket,
        runtime_version=version,
        tui_proxy_socket_path=proxy_socket,
        tui_proxy_factory=proxy_factory,
        native_tui_factory=native_proxy_factory,
        native_cwd=cwd if native_launch else None,
        require_tui_selection=managed_permissions,
        approvals=ApprovalSupport.ANSWERABLE,
        user_input=InputSupport.ANSWERABLE,
        bind=lambda binding: link.bind(binding),
        suspend=lambda: link.suspend(),
        session_id_prefix=session_id_prefix,
    )
    link = BridgeLink(
        socket_path, None, driver, project_root=cwd, client_id=client_id, ensure_bridge=ensure_bridge if start_bridge else None,
        perform_bound=driver.perform_bound, capture_state=driver.state, lease_lost=driver.lease_lost,
    )
    terminal = termios.tcgetattr(sys.stdin.fileno())
    stderr = sys.stderr
    app_server: subprocess.Popen[bytes] | None = None
    terminal_process: subprocess.Popen[bytes] | None = None
    speech: subprocess.Popen[bytes] | None = None
    speech_noted = False
    voice_focused = False
    log: Any = None
    signals = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
    previous = {number: signal.getsignal(number) for number in signals}

    def stop(signal_number: int, _frame: object) -> None:
        raise _Stopped(signal_number)

    for number in signals:
        signal.signal(number, stop)
    code = 0
    stopped_by = 0
    fallback_thread: UUID | None = None
    fallback_before_tui = False
    try:
        app_server = subprocess.Popen(
            [codex, "app-server", "--listen", f"unix://{app_socket}"],
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        _wait_for_socket(app_socket, app_server, "the Codex app-server")
        link.start()
        driver.start(link.emit)
        _wait_for_socket(proxy_socket, app_server, "the Codex TUI proxy")
        if voice is not None:
            speech = _start_voice(voice, runtime_directory() / f"codex-{digest}-voice.log")
        # The TUI owns the terminal now; diagnostics from host threads go to
        # an owner-only log instead of the screen.
        descriptor = os.open(
            runtime_directory() / f"codex-{digest}-host.log", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600
        )
        log = os.fdopen(descriptor, "a", encoding="utf-8")
        sys.stderr = log
        terminal_command = tui if native_launch else [
            sys.executable, str(_RELAY), *redaction_arguments(), "--guard-ctrl-c", "--", *tui,
        ]
        terminal_process = subprocess.Popen(terminal_command, cwd=cwd)
        while True:
            returned = terminal_process.poll()
            if returned is not None:
                if native_launch and returned < 0:
                    stopped_by = -returned
                code = returned
                break
            if native_resume:
                try:
                    fallback_thread = native_resume_fallbacks.get_nowait()
                except Empty:
                    pass
                else:
                    break
            if app_server.poll() is not None:
                print("deskhelm host: the Codex app-server exited", file=sys.stderr)
                code = 1
                break
            if speech is not None and not speech_noted and speech.poll() is not None:
                # The TUI goes on without voice; the voice log says why.
                print(f"deskhelm host: the voice host stopped with code {speech.returncode}", file=sys.stderr)
                speech_noted = True
            if speech is not None and not speech_noted and not voice_focused:
                binding = link.connected_session()
                if binding is not None and binding == driver.initial_binding():
                    # --voice explicitly focuses the first confirmed selection once.
                    voice_focused = True
                    _focus(socket_path, binding, f"{client_id}-focus")
            time.sleep(0.1)
    except _Stopped as stopped:
        stopped_by = stopped.signal_number
        code = 128 + stopped_by
    except (OSError, RuntimeError, ValueError) as error:
        print(f"deskhelm host: {error}", file=stderr)
        # Before starting the TUI, nothing could have selected a user thread.
        # Once the terminal has run, its exit must never replay that launch.
        fallback_before_tui = native_launch and terminal_process is None
        code = 1
    finally:
        for number in signals:
            signal.signal(number, signal.SIG_IGN)
        if terminal_process is not None:
            _stop(terminal_process, group=False)
        _restore_terminal(terminal)
        sys.stderr = stderr
        if log is not None:
            log.close()
        if speech is not None:
            _stop(speech, group=True)
            if speech_noted:
                print("deskhelm host: voice stopped early; see codex-*-voice.log in the runtime directory", file=sys.stderr)
        driver.close()
        link.close()
        if app_server is not None:
            _stop(app_server, group=True)
        for path in (app_socket, proxy_socket):
            path.unlink(missing_ok=True)
        for number, handler in previous.items():
            signal.signal(number, handler)
    if stopped_by:
        # Everything is cleaned up; end the way the stop signal would have.
        return stop_by_signal(stopped_by)
    if fallback_before_tui:
        return _exec_native_codex(codex, native_args or ())
    if fallback_thread is not None:
        # The picker already chose the thread. Let the local CLI apply its
        # native saved/current directory preference to that same selection.
        args = ["resume", str(fallback_thread)]
        if native_model is not None:
            args.extend(("--model", native_model))
        return _exec_native_codex(codex, args)
    return code


def _exec_native_codex(codex: str, args: list[str] | tuple[str, ...]) -> int:
    try:
        os.execvp(codex, [codex, *args])
    except OSError as error:
        print(f"deskhelm host: could not start Codex: {error.strerror}", file=sys.stderr)
        return 1


def _interactive_terminal() -> bool:
    # Under project-secrets stdout is a pipe; the relay draws on /dev/tty.
    if not sys.stdin.isatty():
        return False
    try:
        os.close(os.open("/dev/tty", os.O_WRONLY | os.O_NOCTTY))
    except OSError:
        return False
    return True


def redaction_arguments() -> list[str]:
    """Hide injected voice settings from the TUI output, as the v1 relay did."""
    arguments: list[str] = []
    for name in VOICE_ENVIRONMENT:
        if os.environ.get(name):
            arguments.extend(("--redact-env", name))
    return arguments


def check_voice(arguments: list[str]) -> bool:
    """Run the voice host preflight; its messages name settings, never values."""
    try:
        command, environment = voice_host_command([*arguments, "--check"])
        checked = subprocess.run(
            command,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            timeout=VOICE_CHECK_SECONDS,
            check=False,
        )
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        print(f"deskhelm host: the voice check did not finish: {error}", file=sys.stderr)
        return False
    if checked.returncode != 0:
        sys.stderr.write(checked.stderr)
    return checked.returncode == 0


def _start_voice(arguments: list[str], log_path: Path) -> subprocess.Popen[bytes]:
    command, environment = voice_host_command(arguments)
    descriptor = os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        return subprocess.Popen(
            command,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=descriptor,
            stderr=descriptor,
            start_new_session=True,
        )
    finally:
        os.close(descriptor)


def _focus(socket_path: Path, session: SessionKey, client_id: str) -> None:
    client = BridgeClient(socket_path, client_id=client_id)
    client.start()
    try:
        if client.wait_ready(OPEN_TIMEOUT_SECONDS):
            client.command("focus", session)
    finally:
        client.close()


def _accepts(path: Path) -> bool:
    probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        probe.settimeout(1.0)
        probe.connect(str(path))
    except OSError:
        return False
    finally:
        probe.close()
    return True


def _wait_for_socket(path: Path, process: subprocess.Popen[bytes], component: str) -> None:
    deadline = time.monotonic() + START_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"{component} exited during startup")
        if path.is_socket():
            return
        time.sleep(0.05)
    raise RuntimeError(f"{component} did not start")


def _stop(process: subprocess.Popen[bytes], *, group: bool) -> None:
    """Stop a child, including its process group when the host owns it."""
    if process.poll() is not None:
        return
    first, last = (signal.SIGINT, signal.SIGKILL) if group else (signal.SIGTERM, signal.SIGKILL)
    for signal_number in (first, last):
        try:
            if group:
                os.killpg(process.pid, signal_number)
            else:
                process.send_signal(signal_number)
        except ProcessLookupError:
            return
        try:
            process.wait(timeout=STOP_TIMEOUT_SECONDS)
            return
        except subprocess.TimeoutExpired:
            continue


def _restore_terminal(attributes: list[Any]) -> None:
    # A relay that was killed leaves the terminal raw.
    try:
        termios.tcsetattr(sys.stdin.fileno(), termios.TCSADRAIN, attributes)
    except (OSError, termios.error, ValueError):
        pass
