# Bridge

The standard-library packages behind the `deskhelm` command: the protocol v2
Bridge, the session-host runtime, the shared client runtime, and the
surfaces. They need Python 3.11 or newer and no runtime dependency; only the
right-Alt listener needs the optional `ptt` extra (`evdev`). Agent adapters
live in [`adapters/`](../adapters/) and the voice library in
[`voice/`](../voice/).

| Package | Role |
|---|---|
| `deskhelm_protocol` | Protocol v2 models, NDJSON framing, and runtime paths |
| `deskhelm_core` | The Bridge: a single-threaded actor without I/O behind a Unix socket server |
| `deskhelm_host` | The session-host runtime: Bridge link and start, vendor process helpers, and `simulate` |
| `deskhelm_client` | The client runtime every surface shares, with one copy of result wording and the transcript fold |
| `deskhelm_web` | The loopback web page |
| `deskhelm_dashboard` | The terminal dashboard |
| `deskhelm_voice_host` | The voice host and its right-Alt listener |
| `deskhelm_cli` | The `deskhelm` command, including `deskhelm audio` |

[`protocol/deskhelm-v2.md`](../protocol/deskhelm-v2.md) is the wire contract,
and ADR 0043 records the architecture.

## Bridge

The Bridge owns session facts, focus, command routing, idempotency receipts,
and approval tickets. It runs no agent process and imports no adapter or voice
code. Its default socket is `$XDG_RUNTIME_DIR/deskhelm/bridge.sock`, or
`/tmp/deskhelm-<uid>/bridge.sock` without `XDG_RUNTIME_DIR`.

A host starts the Bridge before its first session opens, with output in
`bridge.log` in the same directory, and leaves it running on exit. A socket
held by anything other than a v2 Bridge is named and refused. To run the
Bridge in the foreground instead:

```bash
deskhelm bridge [--socket PATH]
```

Restarting the Bridge does not stop agents. Each host keeps its vendor
process, reconnects with jittered backoff, and reopens its session with the
requests that are still open.

## Session Hosts

Each session runs in its own host process, started in the project directory.
The host's Bridge connection is the session lease.

```bash
deskhelm codex [--voice [--default-source]] [--yolo] [--check]
deskhelm agent claude
deskhelm agent claude resume <native-session-uuid>
deskhelm agent grok
deskhelm simulate
```

`deskhelm codex` runs the managed Codex TUI in this terminal.
Bare `deskhelm agent claude` in a foreground Linux terminal starts the Bridge
as needed and opens the native Claude TUI there. The App and Web share that
process. A noninteractive Claude launch or explicit UUID handoff uses
stream-json over stdin. [Codex TUI](../adapters/codex/README.md) ·
[Claude TUI](../docs/decisions/0057-claude-native-terminal-bridge.md)

`deskhelm simulate` opens a demo
session that needs no agent: each prompt gets a scripted turn, and a prompt
containing `approve` or `批准` first asks for an approval.

For a foreground Claude Code session, use `deskhelm shell-init --install zsh`
or `deskhelm shell-init --install bash`, open a new terminal, run `deskhelm`, enter `0`,
then run `claude` in the project. Supported launches use a per-session mod and
host. The native terminal stays open while Web or Android sends text to the
idle session, answers a matching one-time permission request or responds
to a grouped [Claude question](../docs/decisions/0063-claude-operator-questions.md). The same
integration can bind a startup `claude --resume <UUID>` in the original
project. [Foreground Claude integration](../docs/decisions/0057-claude-native-terminal-bridge.md)

Verified unbound Claude terminals appear under **仅发现** and
offer a local handoff command. Exit the current writer before resuming the same
UUID in another terminal or stream-json host. [Claude Code handoff](../docs/decisions/0056-claude-native-session-handoff.md)

## Surfaces

Surfaces connect as clients through `deskhelm_client`: one connection per
process, a console resumed from its cursor on the same Bridge instance and
reset on a new one, and commands that are never retried. Approvals are
decided by Bridge approval id, so a reconnecting surface still sees them.

```bash
deskhelm [--host <LAN IPv4>] [--web-port 8766] [--lan-port 8767] [--no-relay]
deskhelm web [--port 8766] [--allow-remote]
deskhelm pair [--host <LAN IPv4>] [--port 8767] [--socket PATH]
deskhelm dashboard
deskhelm settings
deskhelm sessions
deskhelm focus --agent-id ID --session-id ID --project-id ID
```

The commands above take `--socket` to name another Bridge.

`deskhelm` checks the default Bridge and native session discovery before
opening the menu, including on reattachment. A custom socket only starts
its own Bridge. `deskhelm --background` starts the two local services
without opening network listeners. `deskhelm stop` stops only discovery.

`deskhelm init` and interactive `deskhelm shell-init --install zsh` or
`--install bash` offer systemd user startup. For scripts, pass
`--autostart` to enable and start the login job, or `--no-autostart` to
disable future starts while keeping running processes. Without a choice
the setting is unchanged. The unit runs `~/.local/bin/deskhelm --background`
once at login. `systemctl --user is-enabled deskhelm.service` checks the
login setting. The job can show `active (exited)` after starting the daemons.
The menu checks the actual processes independently of the login setting.

The connection menu serves Web on loopback,
offers LAN pairing and connects the saved relay if configured. Run the same
command again to bring the connection menu to the current terminal. Each
Bridge has one background connection service. Enter `0` on the overview or QR
screen, press Ctrl+C or close the terminal to detach. A fresh attachment
clears unredeemed codes and unfinished confirmations. Exit old
individual listeners before switching. A failed listener is reported on
the overview, leaving other listeners up. Enter `1` for the Web overview,
`2` for LAN pairing, `3` to enable, disable or pair each saved gateway, or `q` to stop these listeners
and leave the Bridge and Agent terminals running. On a QR screen, `4` shows
the URI, `5` manages devices by number and `6` or Enter refreshes the code.
Switching views clears the old code. Use `--no-relay` or
`--no-lan` to omit a route. Both `deskhelm pair` and `deskhelm` remember an interactive
choice among LAN addresses for this Bridge. `--host` overrides it once.

Kitty 0.40 and newer can draw each QR cell as eight blocks, halving both
dimensions while retaining the four-module margin. Other terminals keep
the half-block layout. At the two-minute deadline the QR turns gray and
shows **已过期** across its center. The old link is unavailable. Press Enter
to issue a fresh code.

For **新建会话**, enter `7` in the connection menu. Confirmed directory grants
are saved per Bridge for all enabled listeners, including the configured
public relay. Removing a grant takes effect without closing agent terminals.
Launch flags such as `--launch-root work="$HOME/project"` override the saved
list for one run. Stop the service with `q` before changing its flags. For separate
grants use standalone `web`, `pair` or `link`. This grants authenticated operators
on that listener access to browse directory names and start installed
Agents under that root, including the root itself. To allow only one
directory use `--launch-project`. Both options can be repeated. Keep Kitty
available in the workstation's graphical session. [Launch contract](../docs/decisions/0061-operator-directory-browser.md)


Managed Claude sessions default to native approvals, not read-only access. Authenticated operators can confirm full access at launch or switch an idle, supported stream-json session between default and full access. Full access extends beyond the selected directory and survives disconnects. Foreground terminals do not offer switching. [ADR 0071](../docs/decisions/0071-claude-thread-access.md)

Granting a launch directory also allows every authenticated operator on that
listener to choose full access for a new Codex process. The default remains
read-only with on-request approvals. Confirming full access starts Codex with
`--yolo`; the selected directory is not a containment boundary. [ADR 0069](../docs/decisions/0069-codex-launch-access.md)

The Android app pairs with `deskhelm pair` on the LAN. Its terminal QR
pins the TLS certificate and grants one device credential. The listener shares
the operator projection with the page. In standalone pairing, use `1` for the URI,
`2` to manage devices, `3` or Enter for a new code, and `q` to stop. [Android setup](../android/README.md)

`deskhelm web` serves on `127.0.0.1:8766` by default and prints a `?token=` link once.
Opening it sets an HttpOnly, SameSite=Strict cookie for 30 days and redirects
to a token-free address. The token lives with mode 0600 in the runtime
directory. A loopback bind accepts only `127.0.0.1` and `localhost` Host
headers, and a POST needs a JSON body and, when the browser sends one, a
same-origin Origin. `--allow-remote` is required to bind elsewhere. A page
opened later receives the Bridge's bounded recent window and the pending
approvals, which is not durable history. Browsing a session does not focus
it.

The page lists sessions by project with their state, a preview, pending
approvals, and a mark for activity you have not looked at; the tab title
counts the approvals waiting anywhere. A reply renders Markdown; a tool row
shows its command or path, opens to its output, and says whether it
completed, failed, or was declined; an approval waits inline with the
command or paths it would allow and a countdown, then says how it ended; a
question from the agent shows its options and takes an answer, or says how
it was answered in the agent; the stop button interrupts a working turn; and
a details panel shows the runtime, capabilities, model, MCP servers, and
skills. Enter sends and Shift+Enter adds a line. The server builds each
transcript with `deskhelm_client.transcript` and sends a snapshot, then
revisioned patches (ADR 0044); the page is plain ES modules in
`deskhelm_web/assets/js/` with no build step. `tools/check-web-page.py`
checks it in Chrome.

The dashboard uses `j`/`k` to move, `f` to focus, `i` to interrupt, `a`/`r`
to approve or reject, and `q` to quit. Focus decides which session voice
speaks to.

## Terminal settings and shortcuts

`deskhelm settings [--socket PATH]` edits the default web port for the selected
Bridge. Enter `e` to edit, `s` to save, and `q` to leave and discard any unsaved
edit. Ports are `1`–`65535`, and `0` lets the OS allocate a port. A saved port
takes effect at the next `deskhelm web` launch for that socket. An explicit
`deskhelm web --port PORT` overrides it for one launch. Preferences live under
`${XDG_CONFIG_HOME:-$HOME/.config}/deskhelm/bridges/`, keyed by the resolved
socket path. The settings panel works with the Bridge stopped.

| Existing setting | Entry point and scope |
|---|---|
| Default web port | Terminal settings for one Bridge, or `deskhelm web --port` for one launch |
| Web bind and token file | `deskhelm web --host`, `--allow-remote`, `--token-path` for one launch |
| Web theme | Theme button, saved in that browser |
| Voice devices and model paths | DeskHelm environment and voice flags as described below |
| Agent model and reasoning effort | Session controls for supported agents, with vendor defaults managed by the vendor CLI |

In Kitty, add these optional mappings to `kitty.conf`. Replace the path in both
lines with the absolute socket path used when launching your agent. For the
default Bridge, omit `--socket` and its argument. Use the full path to your
DeskHelm launcher if Kitty cannot find `deskhelm` on its `PATH`.

```conf
map alt+shift+b launch --type=tab --cwd=current --tab-title=Dashboard deskhelm dashboard --socket "/absolute/path/to/bridge.sock"
map alt+shift+s launch --type=tab --cwd=current --tab-title=Settings deskhelm settings --socket "/absolute/path/to/bridge.sock"
```

Both mappings open a separate tab. Press `q` in either panel to close it and
return to the original Agent tab. The equivalent commands in separate
terminals or panes are

```bash
socket=/absolute/path/to/bridge.sock
deskhelm codex --socket "$socket"       # Agent terminal
deskhelm dashboard --socket "$socket"   # Dashboard terminal
deskhelm settings --socket "$socket"    # Settings terminal
```

## Voice Host

```bash
deskhelm voice [--default-source] [--check]
deskhelm codex --voice [--default-source]
```

The voice host runs in the [`voice/runtime`](../voice/runtime/) environment
through `uv` and attaches at the voice tier, which may only submit prompts and
answer approvals. Holding right Alt speaks to the focused session. An
approval phrase answers that session's single answerable approval and never
becomes a prompt; with no approval or several, it is refused. Spoken `取消`
discards the utterance. Notices come from console transitions, so the voice
tier never sees content.

Model and audio settings come from `DESKHELM_ALPHA_VOICE_SOURCE`,
`DESKHELM_ALPHA_VOICE_SINK`, `DESKHELM_ALPHA_ASR_MODEL_DIRECTORY`, and
`DESKHELM_ALPHA_TTS_DIRECTORY`; the source-checkout launcher injects them
through `project-secrets`. A configured device that is not connected fails
with a message that names the setting, not the device; `--default-source` or
`--default-sink` uses the computer's current default instead. `--check`
validates models, audio, and the key without opening audio.

The right-Alt listener runs as a child with the root environment's Python. It
reads `/dev/input/deskhelm-ptt-kbd` without a grab, and a lock on `ptt.lock`
admits one listener.

## Audio Diagnostics

```bash
deskhelm audio status --list
deskhelm audio test-input --seconds 2
deskhelm audio test-output
```

`status` resolves PipeWire devices without opening audio. `test-input` keeps
PCM in memory only long enough to measure it, and `test-output` plays a short
low-volume tone. A configured device that is missing fails instead of falling
back.

## Tests

```bash
uv run --locked python -m unittest tests.test_core tests.test_core_server \
  tests.test_host_link tests.test_drivers tests.test_codex_host \
  tests.test_replay_transcripts tests.test_client tests.test_transcript \
  tests.test_web_surface tests.test_dashboard_v2 tests.test_voice_host \
  tests.test_cli_switch tests.test_simulate tests.test_user_launcher tests.test_settings -v
```
