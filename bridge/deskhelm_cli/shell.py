"""Opt-in interactive Bash/Zsh entry points for native agent terminals."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import fcntl
import os
from pathlib import Path
import shutil
import stat
import sys

from deskhelm_host.bridge_process import bridge_protocol
from deskhelm_protocol.paths import default_socket_path, runtime_directory

from . import startup
from .discovery import _request


_INIT_LINE = 'command -v deskhelm >/dev/null 2>&1 && eval "$(command deskhelm shell-init)"'
_YOLO = ("--yolo", "--dangerously-bypass-approvals-and-sandbox")

_FUNCTION = r"""
if [[ $- == *i* ]] && ! alias codex >/dev/null 2>&1 && ! typeset -f codex >/dev/null 2>&1; then
  function codex {
    if [[ -t 0 && -t 1 && -S "${XDG_RUNTIME_DIR:-/tmp/deskhelm-${UID}}/deskhelm/discovery.sock" ]] &&
       command -v deskhelm >/dev/null 2>&1; then
      case ${1-} in
        ''|--yolo|--dangerously-bypass-approvals-and-sandbox|-m*|--model|--model=*|resume)
          if (( $# == 0 )) || builtin printf '%s\0' "$@" | command deskhelm _shell-codex --check-stdin; then
            command deskhelm _shell-codex "$@"
            return $?
          fi ;;
      esac
    fi
    command codex "$@"
  }
fi"""

_FUNCTION += r"""
if [[ $- == *i* ]] && ! alias claude >/dev/null 2>&1 && ! typeset -f claude >/dev/null 2>&1; then
  function claude {
    local deskhelm_runtime="${XDG_RUNTIME_DIR:-/tmp/deskhelm-${UID}}/deskhelm"
    local deskhelm_check=""
    if [[ -t 0 && -t 1 ]]; then
      if [[ -S "$deskhelm_runtime/discovery.sock" ]]; then
        deskhelm_check=--check-stdin
      elif [[ -S "$deskhelm_runtime/bridge.sock" && $# -gt 0 ]]; then
        # Explicit DeskHelm launches can hold a UUID while discovery is off.
        deskhelm_check=--check-uuid-stdin
      fi
      if [[ -n "$deskhelm_check" ]] && command -v deskhelm >/dev/null 2>&1 &&
         { (( $# == 0 )) || builtin printf '%s\0' "$@" | command deskhelm _shell-claude "$deskhelm_check"; }; then
        command deskhelm _shell-claude "$@"
        return $?
      fi
    fi
    command claude "$@"
  }
fi"""


@dataclass(frozen=True)
class _Launch:
    resume: bool = False
    model: str | None = None
    yolo: bool = False


def _interactive_launch(args: list[str]) -> _Launch | None:
    """Recognize argument shapes that can retain the vendor's interactive semantics."""
    model = None
    resume = False
    yolo = False
    target = None
    picker_flags = set()
    arguments = iter(args)
    for arg in arguments:
        if arg in ("-m", "--model") or arg.startswith(("-m", "--model=")):
            if model is not None:
                return None
            if arg in ("-m", "--model"):
                model = next(arguments, "")
            elif arg.startswith("--model="):
                model = arg[len("--model="):]
            else:
                model = arg[2:].removeprefix("=")
            if not model or model.startswith("-"):
                return None
        elif arg in _YOLO and not yolo:
            yolo = True
        elif arg == "resume" and not resume:
            resume = True
        elif resume and arg in ("--last", "--all"):
            if arg in picker_flags:
                return None
            picker_flags.add(arg)
        elif resume and target is None and arg and not arg.startswith("-"):
            target = arg
        else:
            return None
    if (target is not None and "--last" in picker_flags) or (resume and yolo):
        return None
    return _Launch(resume=resume, model=model, yolo=yolo)


def initialize(args: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="deskhelm shell-init",
        description="Print the interactive Bash/Zsh functions for Codex and Claude, or add them to a startup file.")
    parser.add_argument("--install", choices=("bash", "zsh"), help="enable the functions in new interactive shells")
    startup.add_option(parser)
    options = parser.parse_args(args)
    shell = options.install
    if shell is None:
        if options.autostart is not None:
            parser.error("use --install with this option, or run deskhelm init")
        print(_FUNCTION)
        return 0
    path = (Path(os.environ.get("ZDOTDIR") or Path.home()) / ".zshrc"
            if shell == "zsh" else Path.home() / ".bashrc")
    line = _INIT_LINE.encode("ascii")
    try:
        fd = os.open(path, os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_NONBLOCK, 0o600)
        with os.fdopen(fd, "rb+") as config:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
                raise OSError("expected a shell startup file owned by this user")
            fcntl.flock(fd, fcntl.LOCK_EX)
            for existing in config:
                if existing.rstrip(b"\r\n") == line:
                    break
            else:
                end = config.seek(0, os.SEEK_END)
                if end:
                    config.seek(-1, os.SEEK_END)
                newline = b"\n" if end and config.read(1) != b"\n" else b""
                config.write(newline + line + b"\n")
    except OSError as error:
        print(f"deskhelm: cannot enable shell integration in {path}: {error}", file=sys.stderr)
        return 1
    print(f"Codex and Claude integration enabled in {path}. Open a new terminal, or run the following here:\n{_INIT_LINE}")
    return startup.configure(options.autostart)


def launch(args: list[str]) -> int:
    """A stale socket or an unsupported invocation must still start the vendor CLI."""
    # The shell checks candidate arguments via stdin so a positional prompt
    # never enters the DeskHelm process list. Unknown shapes stay with Codex.
    if args == ["--check-stdin"]:
        data = sys.stdin.buffer.read(16385)
        if len(data) > 16384 or not data.endswith(b"\0"):
            return 1
        return int(_interactive_launch([os.fsdecode(arg) for arg in data[:-1].split(b"\0")]) is None)
    executable = shutil.which("codex")
    if executable is None:
        print("deskhelm: codex is not on PATH", file=sys.stderr)
        return 127
    bridge = default_socket_path()
    options = _interactive_launch(args)
    if options is not None and sys.stdin.isatty() and sys.stdout.isatty():
        try:
            active = (_request(runtime_directory() / "discovery.sock", b"?", timeout=0.5)
                      and bridge_protocol(bridge, timeout=0.5, require_presence=True) == "v2")
        except (OSError, RuntimeError):
            active = False
        if active:
            from deskhelm_codex_adapter.host import run_codex_host
            from deskhelm_host.__main__ import session_for

            cwd = Path.cwd()
            session, digest = session_for("codex", cwd, project_id=cwd.name or "codex")
            return run_codex_host(cwd=cwd, session=session, digest=digest, socket_path=bridge,
                                  client_id=f"deskhelm-host-codex-{digest}", codex=executable,
                                  start_bridge=False, native_launch=True, yolo=options.yolo,
                                  native_args=tuple(args), native_resume=options.resume, native_model=options.model)
    os.execv(executable, ["codex", *args])
