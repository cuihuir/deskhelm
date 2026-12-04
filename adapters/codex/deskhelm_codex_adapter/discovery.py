"""Observe local Codex TUIs using Linux terminal and process metadata."""

from __future__ import annotations

from contextlib import suppress
from dataclasses import dataclass
import os
from pathlib import Path
import re
import stat
import sys
import termios
from uuid import UUID, uuid5

from deskhelm_protocol.paths import runtime_directory


_MAX_PROCESSES = 32768
_MAX_ANCESTORS = 64
_MAX_ARGV_BYTES = 256 * 1024
_TERMINAL_NAMESPACE = UUID("28f5de5f-c6a3-4b59-bb38-e1daee7b29f3")
_NATIVE_BINARY = re.compile(r"codex(?:-(?:x86_64|aarch64)-unknown-linux-(?:musl|gnu))?")
_MANAGED_PROXY = re.compile(rb"codex-(?:[0-9a-f]{12}|[0-9a-f]{16})-tui\.sock")
_TERMINAL_SERVERS = frozenset({
    "alacritty", "foot", "ghostty", "gnome-terminal-server", "kitty", "konsole", "ptyxis-agent",
    "screen", "tmux", "urxvt", "wezterm-gui", "xfce4-terminal", "xterm",
})
_NON_TUI_COMMANDS = frozenset({
    b"a", b"app", b"app-server", b"apply", b"archive", b"cloud", b"cloud-tasks", b"completion", b"debug",
    b"delete", b"doctor", b"e", b"exec", b"exec-server", b"execpolicy", b"features", b"git-credential", b"help",
    b"login", b"logout", b"mcp", b"mcp-server", b"migrate-nfs-db", b"migrate-rollouts", b"plugin", b"queue",
    b"remote-control", b"responses-api-proxy", b"review", b"sandbox", b"tcp-tunnel", b"unarchive", b"update",
})
# Skip these arguments' values so, for example, a profile called "review"
# isn't mistaken for a subcommand. Other options do not need to be recognized.
_DIRECTORY_OPTIONS = {b"-C", b"--cd"}
_VALUE_OPTIONS = _DIRECTORY_OPTIONS | {
    b"-a", b"--ask-for-approval", b"--add-dir", b"-c", b"--config", b"--disable", b"--enable",
    b"-i", b"--image", b"--local-provider", b"-m", b"--model", b"-p", b"--profile", b"-s", b"--sandbox",
    b"--remote", b"--remote-auth-token-env",
}


@dataclass(frozen=True)
class _Process:
    state: bytes
    parent: int
    group: int
    tty: int
    foreground_group: int
    start: int

    @property
    def foreground(self) -> bool:
        return (
            self.tty != 0 and self.group > 0 and self.group == self.foreground_group
            and self.state not in {b"Z", b"X", b"x", b"T", b"t"}
        )


def discover() -> list[tuple[str, str]] | None:
    """Return live terminal identities and basenames, or None if the scan fails."""
    return _discover(Path("/proc")) if sys.platform == "linux" else None


def _discover(proc: Path) -> list[tuple[str, str]] | None:
    uid = os.geteuid()
    runtime = os.fsencode(os.path.abspath(runtime_directory()))
    try:
        with (proc / "sys/kernel/random/boot_id").open("rb") as file:
            boot = UUID(file.read(64).strip().decode("ascii"))
        processes = _native_processes(proc, uid)
    except (OSError, ValueError):
        return None

    sessions: dict[tuple[int, int], tuple[str, str]] = {}
    for pid, path in sorted(processes.items()):
        try:
            process = _read_process(path)
            terminal = process.tty, process.group
            if not process.foreground or terminal in sessions or not _raw_terminal(path, process.tty):
                continue
            directory = _terminal_directory(path, runtime)
            if directory is None or _has_codex_ancestor(proc, process, processes):
                continue
            project = _project_name(path, directory)
            # A process can exit, change jobs or be reused while procfs is read.
            current = _read_process(path)
            if not current.foreground or process.start != current.start or terminal != (current.tty, current.group):
                continue
            identifier = uuid5(_TERMINAL_NAMESPACE, f"{boot}:{uid}:{pid}:{process.start}:{process.tty}")
            sessions[terminal] = f"terminal-{identifier}", project
        except (OSError, ValueError, termios.error):
            continue
    return sorted(sessions.values())


def _native_processes(proc: Path, uid: int) -> dict[int, Path]:
    processes = {}
    with os.scandir(proc) as entries:
        for index, entry in enumerate(entries):
            if index >= _MAX_PROCESSES:
                raise OSError("Linux process count exceeds discovery limit")
            if not entry.name.isdecimal():
                continue
            try:
                if entry.stat(follow_symlinks=False).st_uid != uid:
                    continue
                path = Path(entry.path)
                name = (path / "exe").readlink().name.removesuffix(" (deleted)")
                if _NATIVE_BINARY.fullmatch(name):
                    processes[int(entry.name)] = path
            except OSError:
                continue
    return processes


def _read_process(path: Path) -> _Process:
    # /proc/PID/stat field 22 is the boot-relative process start time. Its
    # command field can contain parentheses, so split after the final one.
    with (path / "stat").open("rb") as file:
        fields = file.read(4096).rsplit(b")", 1)[-1].split()
    if len(fields) < 20:
        raise ValueError("incomplete Linux process stat")
    return _Process(fields[0], int(fields[1]), int(fields[2]), int(fields[4]) & 0xFFFFFFFF,
                    int(fields[5]), int(fields[19]))


def _raw_terminal(path: Path, tty: int) -> bool:
    # Codex initializes raw input even in inline mode. Foreground membership
    # alone also accepts CLI commands simply inheriting a shell's terminal.
    for fd in ("0", "1"):
        metadata = (path / "fd" / fd).stat()
        if not stat.S_ISCHR(metadata.st_mode) or metadata.st_rdev != tty:
            return False
    descriptor = os.open(path / "fd/0", os.O_RDONLY | os.O_NOCTTY | os.O_NONBLOCK)
    try:
        if os.fstat(descriptor).st_rdev != tty:
            return False
        local_flags = termios.tcgetattr(descriptor)[3]
        return not (local_flags & (termios.ICANON | termios.ECHO))
    finally:
        os.close(descriptor)


def _has_codex_ancestor(proc: Path, process: _Process, native: dict[int, Path]) -> bool:
    # The npm entry point can spawn the native binary in its shell's process
    # group. Follow ancestry instead of requiring the binary to lead the group.
    parent = process.parent
    for _ in range(_MAX_ANCESTORS):
        if parent <= 1:
            return False
        if parent in native:
            return True
        path = proc / str(parent)
        ancestor = _read_process(path)
        # An emulator or multiplexer can outlive the shell that started it.
        if ancestor.tty != process.tty:
            with suppress(OSError):
                if (path / "exe").readlink().name in _TERMINAL_SERVERS:
                    return False
        parent = ancestor.parent
    return True


def _terminal_directory(path: Path, runtime: bytes) -> bytes | None:
    # Read bounded argv only after terminal verification. Never return a
    # prompt, an option value other than the directory, or an endpoint.
    with (path / "cmdline").open("rb") as file:
        argv = file.read(_MAX_ARGV_BYTES + 1)
    if len(argv) > _MAX_ARGV_BYTES or not argv.endswith(b"\0"):
        return None

    arguments = iter(argv[:-1].split(b"\0"))
    next(arguments)  # executable
    directory = b"."
    seen_positional = False
    for arg in arguments:
        if arg == b"--":
            break
        if not arg.startswith(b"-"):
            if not seen_positional and arg in _NON_TUI_COMMANDS:
                return None
            seen_positional = True
            continue
        if arg in {b"-h", b"--help", b"-V", b"--version"}:
            return None
        option, separator, attached = arg.partition(b"=")
        if not option.startswith(b"--") and len(option) > 2 and option[:2] in _VALUE_OPTIONS:
            # Clap accepts -Cdir and -C=dir as well as -C dir.
            option, attached = option[:2], arg[2:].removeprefix(b"=")
            separator = b"="
        if option not in _VALUE_OPTIONS:
            continue
        value = attached if separator else next(arguments, b"")
        if option in _DIRECTORY_OPTIONS and value:
            directory = value
        if option == b"--remote" and value.startswith(b"unix://"):
            parent, name = os.path.split(os.path.normpath(value.removeprefix(b"unix://")))
            if parent == runtime and _MANAGED_PROXY.fullmatch(name):
                return None
    return directory


def _project_name(path: Path, directory: bytes) -> str:
    cwd = path.joinpath("cwd").readlink()
    name = cwd.name
    if directory != b".":
        selected = Path(os.path.normpath(cwd / os.fsdecode(directory)))
        with suppress(OSError):
            if selected.is_dir():
                name = selected.name
    return name if name not in {"", ".."} and name.isprintable() else "Codex"
