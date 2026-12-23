"""Load the DeskHelm mod into one native Claude Code foreground terminal."""

from __future__ import annotations

from contextlib import suppress
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
from typing import NoReturn
from uuid import UUID

from deskhelm_host.bridge_process import bridge_protocol, ensure_bridge
from deskhelm_protocol.paths import default_socket_path, runtime_directory

from .discovery import _read_cli
from .live_transport import process_start_time


_SWITCHES = frozenset({
    "-c", "--continue", "--fork-session", "--verbose", "--debug", "-d",
    "--allow-dangerously-skip-permissions", "--dangerously-skip-permissions",
    "--strict-mcp-config", "--chrome", "--no-chrome", "--ide",
    "--disable-slash-commands", "--ax-screen-reader",
})
_VALUE_OPTIONS = frozenset({
    "--agent", "--debug-file", "--effort", "--mcp-config", "--model", "-n", "--name",
    "--permission-mode", "--plugin-dir", "--plugin-url", "--session-id", "--setting-sources",
})
_OPTIONAL_VALUE_OPTIONS = frozenset({"-r", "--resume", "-w", "--worktree", "--from-pr"})
_SOCKET_ENV = "DESKHELM_CLAUDE_LIVE_SOCKET"
_TOKEN_ENV = "DESKHELM_CLAUDE_LIVE_TOKEN"
_SIDECAR_ENV = ("HOME", "PATH", "CLAUDE_CONFIG_DIR", "XDG_CONFIG_HOME", "XDG_RUNTIME_DIR")
_MAX_SHELL_ARGS = 16384
_MOD = Path(__file__).with_name("live_mod")


def _interactive_options(args: list[str]) -> list[tuple[str, str | None]] | None:
    """Leave prompts, subcommands and unrecognized CLI shapes with the vendor."""
    options: list[tuple[str, str | None]] = []
    index = 0
    while index < len(args):
        flag, assignment, value = args[index].partition("=")
        index += 1
        if flag in _SWITCHES and (not assignment or flag in {"--debug", "-d"}):
            options.append((flag, None))
            continue
        if flag not in _VALUE_OPTIONS and flag not in _OPTIONAL_VALUE_OPTIONS:
            return None
        if assignment:
            if not value:
                return None
        elif index < len(args) and not args[index].startswith("-"):
            value = args[index]
            index += 1
        elif flag in _VALUE_OPTIONS:
            return None
        options.append((flag, value or None))
    return options


def _explicit_native_id(options: list[tuple[str, str | None]]) -> UUID | None:
    flags = {flag for flag, _ in options}
    selectors = {"--session-id"}
    if "--fork-session" not in flags:
        if flags & {"-c", "--continue", "--from-pr"}:
            return None
        selectors.update(("--resume", "-r"))
    values = [value for flag, value in options if flag in selectors]
    if len(values) == 1 and values[0] is not None:
        with suppress(ValueError):
            native_id = UUID(values[0])
            if str(native_id) == values[0].lower():
                return native_id
    return None


def _foreground() -> bool:
    try:
        return (sys.platform == "linux" and sys.stdin.isatty() and sys.stdout.isatty()
                and os.tcgetpgrp(0) == os.getpgrp())
    except OSError:
        return False


def _environment_allows_mod() -> bool:
    def enabled(name: str) -> bool:
        return os.environ.get(name, "").lower() not in {"", "0", "false", "no", "off"}

    return (not any(enabled(name) for name in (
        "CI", "CLAUDECODE", "CLAUDE_CODE_CHILD_SESSION", "CLAUDE_CODE_SAFE_MODE", "CLAUDE_CODE_SIMPLE",
    )) and os.environ.get("CLAUDE_CODE_ENTRYPOINT", "cli") == "cli"
        and _SOCKET_ENV not in os.environ and _TOKEN_ENV not in os.environ)


def _runtime_version(executable: str) -> str:
    try:
        version = _read_cli(executable, "--version", max_bytes=512).decode("utf-8")
    except (OSError, subprocess.SubprocessError, ValueError):
        return "unknown"
    line = version.strip().partition("\n")[0]
    return line[:128] if line and line.isprintable() else "unknown"


def launch_foreground() -> int | None:
    """Start an explicit native Claude launch, or decline when there is no foreground TTY."""
    if not _foreground():
        return None
    executable = shutil.which("claude")
    if executable is None:
        print("deskhelm: claude is not on PATH", file=sys.stderr)
        return 127
    if not _environment_allows_mod():
        print("deskhelm: this environment does not allow the Claude terminal integration", file=sys.stderr)
        return 1
    bridge = default_socket_path()
    try:
        ensure_bridge(bridge)
        _launch_with_mod(executable, ["claude"], bridge, runtime_directory(), _runtime_version(executable))
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as error:
        print(f"deskhelm: cannot connect the Claude terminal: {error}", file=sys.stderr)
    return 1


def launch(args: list[str]) -> int:
    """Replace the launcher with the vendor process so it owns the same TTY."""
    if args in (["--check-stdin"], ["--check-uuid-stdin"]):
        data = sys.stdin.buffer.read(_MAX_SHELL_ARGS + 1)
        if len(data) > _MAX_SHELL_ARGS or not data.endswith(b"\0"):
            return 1
        options = _interactive_options([os.fsdecode(arg) for arg in data[:-1].split(b"\0")])
        if options is None:
            return 1
        return int(args == ["--check-uuid-stdin"] and _explicit_native_id(options) is None)

    executable = shutil.which("claude")
    if executable is None:
        print("deskhelm: claude is not on PATH", file=sys.stderr)
        return 127
    argv = ["claude", *args]
    options = _interactive_options(args)
    if options is not None and _foreground() and _environment_allows_mod():
        from deskhelm_cli.discovery import _request

        native_id = _explicit_native_id(options)
        if native_id is not None:
            from .command import native_session_reserved

            if native_session_reserved(native_id):
                print("deskhelm: this Claude session is already open in DeskHelm; close it first", file=sys.stderr)
                return 1
        bridge = default_socket_path()
        runtime = runtime_directory()
        try:
            if (_request(runtime / "discovery.sock", b"?", timeout=0.5)
                    and bridge_protocol(bridge, timeout=0.5, require_presence=True) == "v2"):
                _launch_with_mod(executable, argv, bridge, runtime, _runtime_version(executable))
        except (OSError, RuntimeError, subprocess.SubprocessError, ValueError):
            # The original invocation remains available when integration is unavailable.
            pass
    os.execv(executable, argv)
    return 1


def _launch_with_mod(executable: str, argv: list[str], bridge: Path, runtime: Path, version: str) -> NoReturn:
    if not runtime.is_absolute() or ":" in str(runtime):
        raise RuntimeError("Claude integration requires an absolute runtime path without a colon")
    info = runtime.stat()
    if info.st_uid != os.geteuid() or info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        raise RuntimeError("Claude integration requires a runtime directory writable only by this user")
    pid = os.getpid()
    start_time = process_start_time(pid)
    if start_time is None:
        raise RuntimeError("could not verify the Claude launcher process")
    private = Path(tempfile.mkdtemp(prefix="cl-", dir=runtime))
    sidecar = None
    try:
        plugin = private / "mod"
        socket_path = private / "m.sock"
        # Claude writes generated type information beside sideloaded mod code.
        shutil.copytree(_MOD, plugin)
        hook = plugin / "hooks" / "register.js"
        hook.write_text(hook.read_text().replace('const registry = "";',
                        f'const registry = {json.dumps(str(private / "r.sock"))};'))
        token = secrets.token_urlsafe(32)
        sidecar_env = {name: os.environ[name] for name in _SIDECAR_ENV if name in os.environ}
        sidecar_env[_TOKEN_ENV] = token
        with socket.socket(socket.AF_UNIX) as listener:
            listener.bind(str(socket_path))
            socket_path.chmod(0o600)
            listener.listen(12)
            sidecar = subprocess.Popen([
                sys.executable, "-m", "deskhelm_claude_adapter.live_host",
                "--listener-fd", str(listener.fileno()), "--bridge", str(bridge),
                "--native-pid", str(pid), "--native-start-time", str(start_time),
                "--version", version, "--claude-executable", str(Path(executable).absolute()),
            ], env=sidecar_env, pass_fds=(listener.fileno(),),
                start_new_session=True, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        env = {**os.environ, _SOCKET_ENV: str(socket_path), _TOKEN_ENV: token}
        # 已启动的 daemon 不会继承本次启动的插件环境。
        os.execve(executable, [argv[0], "--plugin-dir", str(plugin), *argv[1:]], env)
    finally:
        # Exec success hands the private directory to the sidecar.
        if sidecar is not None and sidecar.poll() is None:
            with suppress(OSError):
                sidecar.kill()
            with suppress(OSError, subprocess.TimeoutExpired):
                sidecar.wait(timeout=1)
        shutil.rmtree(private, ignore_errors=True)
