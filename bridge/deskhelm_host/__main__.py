"""Run one session host in the current directory.

``python -m deskhelm_host claude|codex|grok [--socket PATH]`` starts the
vendor here, opens its session on the Bridge (starting the Bridge if needed),
and runs until the vendor exits. ``codex`` runs the managed Codex TUI in this
terminal. The working directory never crosses the protocol; only an opaque
project id and a directory digest do.
"""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import shutil
import signal
import sys
from typing import Any, Callable
from uuid import UUID, uuid4

from deskhelm_protocol import SessionKey
from deskhelm_protocol.model import MAX_IDENTITY_CHARS
from deskhelm_protocol.paths import default_socket_path, runtime_directory

from .bridge_process import bridge_protocol, ensure_bridge
from .exit import stop_by_signal
from .link import BridgeLink

_OPEN_TIMEOUT_SECONDS = 10.0


def build_driver(kind: str, cwd: Path, digest: str) -> Any:
    if kind == "grok":
        from deskhelm_acp_adapter import AcpSession, GrokFlavor, grok_version

        leader = runtime_directory() / f"grok-leader-{digest}.sock"
        return AcpSession(GrokFlavor(leader), cwd, runtime_version=grok_version())
    raise ValueError(f"unknown agent {kind!r}")


def session_for(agent: str, cwd: Path, project_id: str | None = None, session_id: str | None = None) -> tuple[SessionKey, str]:
    """The session a host in ``cwd`` opens, and the directory digest."""
    digest = hashlib.sha256(str(cwd).encode("utf-8")).hexdigest()[:12]
    return SessionKey(agent, session_id or f"local-{digest}", project_id or cwd.name), digest


def _session_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--socket", type=Path, default=None)
    parser.add_argument("--project-id", default=None)
    parser.add_argument("--session-id", default=None, help="session ID, or an ID prefix for Claude or Codex")
    parser.add_argument("--agent-workdir", type=Path, default=None, help="the project directory; defaults to here")
    parser.add_argument("--no-start-bridge", action="store_true", help=argparse.SUPPRESS)


def _codex_arguments(parser: argparse.ArgumentParser) -> None:
    codex = parser.add_argument_group("codex")
    codex.add_argument("--codex-sandbox", choices=("read-only", "workspace-write"), default="read-only")
    codex.add_argument("--yolo", action="store_true", help="full access and no approvals; extremely dangerous")
    codex.add_argument("--prepare-empty-thread", action="store_true", help=argparse.SUPPRESS)
    codex.add_argument("--voice", action="store_true", help="also attach local voice and focus this session")
    codex.add_argument("--default-source", action="store_true", help="voice: use the default microphone")
    codex.add_argument("--codex-executable", default="codex")
    codex.add_argument("--check", action="store_true", help="check Codex, the Bridge, and voice, then exit")
    # The managed TUI always runs in this terminal; the flag stays accepted.
    codex.add_argument("--tui", action="store_true", help=argparse.SUPPRESS)


def _claude_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("command", nargs="?", choices=("resume",), metavar="resume",
                        help="open a saved native Claude session at startup")
    parser.add_argument("native_session_id", nargs="?", type=UUID, metavar="SESSION_ID",
                        help="native Claude session UUID")


def _check_claude_arguments(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    if args.command == "resume":
        if args.agent != "claude":
            parser.error("resume applies to Claude only")
        if args.native_session_id is None:
            parser.error("resume requires a native Claude session UUID")


def main(argv: list[str] | None = None) -> int:
    """``python -m deskhelm_host claude|codex|grok``."""
    parser = argparse.ArgumentParser(prog="deskhelm-host", description="Run one agent session host here.")
    parser.add_argument("agent", choices=("claude", "codex", "grok"))
    _session_arguments(parser)
    _codex_arguments(parser)
    _claude_arguments(parser)
    parser.add_argument("--claude-full-access", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_intermixed_args(argv)
    _check_claude_arguments(parser, args)
    if args.claude_full_access and (args.agent != "claude" or args.command):
        parser.error("--claude-full-access requires a new Claude session")
    codex_only = (args.yolo, args.voice, args.default_source, args.check, args.tui,
                  args.prepare_empty_thread, args.codex_sandbox != "read-only")
    if args.agent != "codex" and any(codex_only):
        parser.error("the codex options apply to codex only")
    return run(parser, args)


def codex_main(argv: list[str] | None = None) -> int:
    """``deskhelm codex``: the managed Codex TUI here, with usage of its own."""
    parser = argparse.ArgumentParser(prog="deskhelm codex", description="Run the managed Codex TUI here as one session.")
    _session_arguments(parser)
    _codex_arguments(parser)
    parser.add_argument("command", nargs="?", choices=("resume",), metavar="resume",
                        help="open a saved native Codex thread at startup")
    parser.add_argument("native_thread_id", nargs="?", type=UUID, metavar="THREAD_ID",
                        help="native Codex thread UUID")
    args = parser.parse_intermixed_args(argv)
    if args.command == "resume":
        if args.native_thread_id is None:
            parser.error("resume requires a native Codex thread UUID")
        if args.check:
            parser.error("resume cannot be combined with --check")
    args.agent = "codex"
    return run(parser, args)


def agent_main(argv: list[str] | None = None) -> int:
    """``deskhelm agent claude|grok``: one Claude Code or Grok session here."""
    parser = argparse.ArgumentParser(
        prog="deskhelm agent",
        description="Run Claude Code or Grok here as one session; prompts stay on the vendor's stdin. "
        "Codex runs as `deskhelm codex`.",
    )
    parser.add_argument("agent", choices=("claude", "grok"))
    _session_arguments(parser)
    _claude_arguments(parser)
    args = parser.parse_intermixed_args(argv)
    _check_claude_arguments(parser, args)
    return run(parser, args)


def run(parser: argparse.ArgumentParser, args: argparse.Namespace) -> int:
    if getattr(args, "default_source", False) and not args.voice:
        parser.error("--default-source needs --voice")

    cwd = (args.agent_workdir or Path.cwd()).expanduser().resolve()
    session, digest = session_for(args.agent, cwd, args.project_id, args.session_id)
    socket_path = args.socket or default_socket_path()
    runtime_directory().mkdir(mode=0o700, parents=True, exist_ok=True)
    bridge = bridge_protocol(socket_path)
    if bridge == "other":
        print(f"deskhelm host: {socket_path} belongs to something other than a v2 Bridge, "
              "such as a v1 Bridge; stop it first", file=sys.stderr)
        return 1
    if args.no_start_bridge and bridge != "v2":
        print("deskhelm host: the selected Bridge is unavailable", file=sys.stderr)
        return 1
    if args.agent == "codex":
        from deskhelm_codex_adapter.host import check_voice, run_codex_host

        voice = None
        if args.voice:
            voice = ["--socket", str(socket_path), *(["--default-source"] if args.default_source else [])]
        if args.check:
            return _check_codex(args.codex_executable, voice, check_voice)
        return run_codex_host(
            cwd=cwd,
            session=session,
            digest=digest,
            socket_path=socket_path,
            client_id=f"deskhelm-host-codex-{digest}",
            codex=args.codex_executable,
            sandbox=args.codex_sandbox,
            yolo=args.yolo,
            voice=voice,
            session_id_prefix=args.session_id,
            start_bridge=not args.no_start_bridge,
            prepare_empty_thread=args.prepare_empty_thread,
            resume_thread_id=getattr(args, "native_thread_id", None),
        )

    if args.agent == "claude":
        return _run_claude(cwd, socket_path, session.project_id, args)

    driver = build_driver(args.agent, cwd, digest)
    link = BridgeLink(
        socket_path,
        session,
        driver,
        project_root=cwd,
        client_id=f"deskhelm-host-{args.agent}-{digest}",
        ensure_bridge=None if args.no_start_bridge else ensure_bridge,
    )
    link.start()
    # Facts sent before the session opens would be lost, so wait briefly.
    if not link.opened.wait(_OPEN_TIMEOUT_SECONDS):
        print("deskhelm host: the Bridge is not reachable yet; continuing", file=sys.stderr)

    stopped: list[int] = []

    def stop(signum, frame) -> None:
        stopped.append(signum)
        driver.close()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        driver.start(link.emit)
    except OSError as error:
        print(f"deskhelm host: cannot start {args.agent}: {error.strerror or error}", file=sys.stderr)
        link.close()
        return 1
    print(f"deskhelm host: {args.agent} session {session.session_id} on {socket_path}", file=sys.stderr)
    try:
        code = driver.wait()
    finally:
        link.close()
    if stopped:
        # A requested stop is not a vendor failure.
        return stop_by_signal(stopped[0])
    return 0 if code == 0 else 1


def _run_claude(cwd: Path, socket_path: Path, project_id: str, args: argparse.Namespace) -> int:
    from deskhelm_claude_adapter.command import NativeSessionUnavailable, native_flags, native_session_lease, runtime_version
    from deskhelm_claude_adapter.driver import ClaudeSession
    from deskhelm_claude_adapter.status_line import StatusLine

    def announce(native_id: UUID) -> None:
        if selected_id is None:
            try:
                reserve(native_id)
            except (OSError, NativeSessionUnavailable):
                print("deskhelm host: could not reserve Claude's native session UUID", file=sys.stderr)
                driver.close()
                return
        print("Resume in Claude after it saves a turn and this host stops.\n"
              f"claude --resume {native_id}", file=sys.stderr)

    executable = shutil.which("claude")
    if executable is None:
        print("deskhelm host: cannot find Claude Code", file=sys.stderr)
        return 1
    executable = str(Path(executable).resolve())
    flags = native_flags(executable)
    resume_id = args.native_session_id
    native_id = resume_id or uuid4()
    resume = resume_id is not None
    hook_events = {b"--include-hook-events", b"--settings"} <= flags
    if resume and (b"--resume" not in flags or not hook_events):
        print("deskhelm host: this Claude CLI cannot verify a native resume", file=sys.stderr)
        return 1
    selected_id = native_id if resume or b"--session-id" in flags else None
    allow_access = selected_id is not None and b"--allow-dangerously-skip-permissions" in flags
    full_access = getattr(args, "claude_full_access", False)
    if full_access and not allow_access:
        print("deskhelm host: Claude does not support access switching", file=sys.stderr)
        return 1
    binding = uuid4().hex
    prefix = (args.session_id or "claude")[:MAX_IDENTITY_CHARS - len(binding) - 1].rstrip()
    session = SessionKey("claude", f"{prefix}-{binding}", project_id)

    stopped: list[int] = []
    reserve: Callable[[UUID], None]
    version = runtime_version(executable)
    driver = ClaudeSession(
        cwd, runtime_version=version, native_id=selected_id,
        resume=resume, executable=executable, on_native_confirmed=announce,
        allow_access=allow_access, full_access=full_access, status_line=StatusLine(cwd, version),
    )

    def stop(signum, frame) -> None:
        stopped.append(signum)
        driver.close()

    try:
        with native_session_lease(selected_id, resume=resume, executable=executable) as reserve:
            link = BridgeLink(
                socket_path, session, driver, project_root=cwd, client_id=f"deskhelm-host-claude-{binding}",
                ensure_bridge=None if args.no_start_bridge else ensure_bridge, capture_state=driver.state,
            )
            previous_term = signal.signal(signal.SIGTERM, stop)
            previous_int = signal.signal(signal.SIGINT, stop)
            try:
                driver.start(link.emit)
                if resume and not driver.wait_ready(_OPEN_TIMEOUT_SECONDS):
                    if not stopped:
                        print("deskhelm host: Claude did not confirm the requested native resume", file=sys.stderr)
                    code = 1
                else:
                    link.start()
                    if not link.opened.wait(_OPEN_TIMEOUT_SECONDS):
                        print("deskhelm host: the Bridge is not reachable yet; continuing", file=sys.stderr)
                    print(f"deskhelm host: claude session {session.session_id} on {socket_path}", file=sys.stderr)
                    code = driver.wait()
            finally:
                driver.close()
                link.close()
                driver.wait()
                signal.signal(signal.SIGTERM, previous_term)
                signal.signal(signal.SIGINT, previous_int)
    except NativeSessionUnavailable as error:
        print(f"deskhelm host: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"deskhelm host: cannot start Claude: {error.strerror or 'local process error'}", file=sys.stderr)
        return 1
    if stopped:
        return stop_by_signal(stopped[0])
    return 0 if code == 0 else 1


def _check_codex(codex: str, voice: list[str] | None, check_voice) -> int:
    from deskhelm_codex_adapter import detect_codex_version
    from deskhelm_codex_adapter.host import accepts_remote_tui_options

    try:
        version = detect_codex_version(codex)
    except RuntimeError as error:
        print(f"deskhelm host: {error}", file=sys.stderr)
        return 1
    if not accepts_remote_tui_options(codex):
        print("deskhelm host: Codex could not accept the remote terminal options", file=sys.stderr)
        return 1
    label = "Codex found (version unavailable)" if version == "unknown" else f"{version} found"
    print(f"deskhelm host: {label}", file=sys.stderr)
    if voice is not None and not check_voice(voice):
        return 1
    print("deskhelm host: codex preflight passed", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
