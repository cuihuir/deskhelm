"""The ``deskhelm`` command (ADR 0043).

Each command runs one protocol v2 session host or surface against the user
Bridge at ``bridge.sock``; ``bridge`` runs the Bridge itself in the
foreground. ``alpha`` remains a hidden alias of ``codex``.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
import os
import sys

USAGE = """usage: deskhelm [options]
       deskhelm <command> [options]

Start the local Bridge and session discovery, then open or reopen the connection
menu for Web, Android LAN and the enabled public gateways. Enter 0 to hide the menu.

options:
  --background           start only the local Bridge and session discovery
  --socket PATH          use another Bridge without native discovery
  --web-port PORT        override the saved loopback Web port
  --host IPv4            select the computer's Wi-Fi or Ethernet address
  --lan-port PORT        use this LAN port (default 8767)
  --no-lan               skip LAN pairing
  --no-relay             connect no public gateway for this run
  --launch-project ID=DIR  allow launches in this directory (repeatable)
  --launch-root ID=DIR     allow browsing and launches under this directory (repeatable)

commands:
  init        choose whether to start local services at login (systemd --user)
  stop        stop native session discovery; leave agent terminals running
  shell-init  enable interactive Codex and Claude launches in Bash or Zsh
  codex       run the managed Codex TUI here as one session (--voice adds voice)
  agent       run the Claude TUI or a Grok host, or hand off a Claude session by UUID
  web         serve the Bridge's web page (default http://127.0.0.1:8766)
  pair        pair an Android phone over local Wi-Fi using a terminal QR code
  relay setup USER@IP  deploy and check your own gateway
  relay       show the public pairing QR using this workstation's saved launcher
  link        pair an Android phone through a public SSH relay using a terminal QR code
  dashboard   watch and steer the sessions in this terminal
  settings    edit DeskHelm settings for a Bridge
  sessions    list the sessions and their pending approvals
  focus       set the session that voice speaks to
  voice       attach local voice to the running Bridge
  simulate    open a demo session that answers prompts with a scripted turn
  bridge      run the Bridge in the foreground; hosts start it on demand
  audio       inspect or test the local audio devices

Run `deskhelm <command> --help` for its options.
"""


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv == ["--background"]:
        from .discovery import manage

        return manage()
    if argv and argv[0] in ("-h", "--help"):
        print(USAGE, end="")
        return 0
    if not argv or argv[0].startswith("-"):
        from .serve import main as open_menu

        return open_menu(argv)
    handler = _COMMANDS.get(argv[0])
    if handler is None:
        print(f"deskhelm: unknown command {argv[0]!r}\n", file=sys.stderr)
        print(USAGE, end="", file=sys.stderr)
        return 2
    return handler(argv[1:])


def _codex(rest: list[str]) -> int:
    from deskhelm_host.__main__ import codex_main

    return codex_main(rest)


def _init(rest: list[str]) -> int:
    from .startup import main as init_main

    return init_main(rest)


def _shell_init(rest: list[str]) -> int:
    from .shell import initialize

    return initialize(rest)


def _shell_codex(rest: list[str]) -> int:
    from .shell import launch

    return launch(rest)


def _shell_claude(rest: list[str]) -> int:
    from deskhelm_claude_adapter.live_launch import launch

    return launch(rest)


def _agent(rest: list[str]) -> int:
    if rest == ["claude"]:
        from deskhelm_claude_adapter.live_launch import launch_foreground

        status = launch_foreground()
        if status is not None:
            return status
    from deskhelm_host.__main__ import agent_main

    return agent_main(rest)


def _web(rest: list[str]) -> int:
    from deskhelm_web.__main__ import main as web_main

    return web_main(rest)


def _dashboard(rest: list[str]) -> int:
    from deskhelm_dashboard.__main__ import main as dashboard_main

    return dashboard_main(rest)


def _pair(rest: list[str]) -> int:
    from .pair import main as pair_main

    return pair_main(rest)


def _link(rest: list[str]) -> int:
    from .link import main as link_main

    return link_main(rest)


def _relay(rest: list[str]) -> int:
    if rest[:1] == ["setup"]:
        from .relay_setup import main as setup

        return setup(rest[1:])
    if rest[:1] == ["invite"]:
        from .relay_setup import invite

        return invite(rest[1:])
    from .link import relay_launcher

    parser = argparse.ArgumentParser(prog="deskhelm relay",
                                     description="Start the configured public link and display its pairing QR.")
    parser.add_argument("--name", help="name of a separate gateway; to deploy one see deskhelm relay setup --help")
    args = parser.parse_args(rest)
    launcher = relay_launcher()
    if args.name is not None:
        from .relay_setup import named_launcher

        try:
            launcher = named_launcher(args.name)
        except ValueError as error:
            parser.error(str(error))
    try:
        os.execv(launcher, [str(launcher)])
    except FileNotFoundError:
        print(f"deskhelm relay: cannot start {launcher}. Configure the workstation launcher "
              "as described in deploy/relay/README.md.", file=sys.stderr)
    except OSError as error:
        print(f"deskhelm relay: cannot start {launcher}: {error.strerror}", file=sys.stderr)
    return 1


def _settings(rest: list[str]) -> int:
    from .settings import main as settings_main

    return settings_main(rest)


def _client(command: str) -> Callable[[list[str]], int]:
    def run(rest: list[str]) -> int:
        from deskhelm_client.__main__ import main as client_main

        return client_main(_options_first(command, rest))

    return run


def _voice(rest: list[str]) -> int:
    from deskhelm_voice_host.launch import exec_voice_host

    return exec_voice_host(rest)


def _simulate(rest: list[str]) -> int:
    from deskhelm_host.simulate import main as simulate_main

    return simulate_main(rest)


def _bridge(rest: list[str]) -> int:
    from deskhelm_core.__main__ import main as core_main

    return core_main(rest)


def _manager(rest: list[str]) -> int:
    from .manager import main as manager_main

    return manager_main(rest)


def _stop(rest: list[str]) -> int:
    from .discovery import manage

    argparse.ArgumentParser(prog="deskhelm stop", description="Stop native session discovery.").parse_args(rest)
    return manage(stop=True)


def _audio(rest: list[str]) -> int:
    from .audio import main as audio_main

    return audio_main(rest)


def _options_first(command: str, rest: list[str]) -> list[str]:
    """``deskhelm focus --socket S …`` keeps working: ``--socket`` goes first."""
    leading: list[str] = []
    remaining: list[str] = []
    index = 0
    while index < len(rest):
        item = rest[index]
        if item == "--socket" and index + 1 < len(rest):
            leading.extend(rest[index : index + 2])
            index += 2
            continue
        if item.startswith("--socket="):
            leading.append(item)
        else:
            remaining.append(item)
        index += 1
    return [*leading, command, *remaining]


_COMMANDS: dict[str, Callable[[list[str]], int]] = {
    "init": _init,
    "stop": _stop,
    "shell-init": _shell_init,
    "_shell-codex": _shell_codex,
    "_shell-claude": _shell_claude,
    "codex": _codex,
    "alpha": _codex,
    "agent": _agent,
    "web": _web,
    "pair": _pair,
    "relay": _relay,
    "_manager": _manager,
    "link": _link,
    "dashboard": _dashboard,
    "settings": _settings,
    "sessions": _client("sessions"),
    "focus": _client("focus"),
    "voice": _voice,
    "simulate": _simulate,
    "bridge": _bridge,
    "audio": _audio,
}
