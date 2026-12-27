# Codex Adapter

`deskhelm codex` runs one Codex session host in the current directory. The
host owns this directory's `codex app-server`, a TUI approval proxy, and a PTY
relay that runs `codex --remote` in this terminal. `CodexSession` in
`driver.py` wraps `CodexAppServerAdapter` and turns its events into protocol
v2 facts.

## Running

```bash
deskhelm codex --check [--voice [--default-source]]
deskhelm codex
deskhelm codex resume <native-thread-uuid>
deskhelm codex --voice [--default-source]
deskhelm codex --yolo
```

- The TUI runs in the read-only sandbox and asks for approval on request.
  `--codex-sandbox workspace-write` lets it write. `--yolo` selects Codex's
  full-access, no-approval policy. Use it only when that access is intended.
- The relay turns a first raw or Kitty-protocol Ctrl-C into clear-input and
  forwards Ctrl-C only on a second press within a short window.
- A second host in the same directory is refused, and stale directory sockets
  are removed. The sockets are `codex-<digest>-app.sock` and
  `codex-<digest>-tui.sock` in the runtime directory, never derived from the
  Bridge socket. The host logs to `codex-<digest>-host.log`.
- On exit the host closes the session and stops this directory's app-server;
  the Bridge keeps running.
- `--voice` preflights voice before the TUI takes the terminal, focuses this
  session, runs the voice host as a child that logs to
  `codex-<digest>-voice.log`, and stops it on exit.
- `--check` asks the installed CLI to parse the remote terminal options in
  help mode. With `--voice`, it also checks the voice models, the PipeWire
  selection, and the right-Alt key without opening audio.
- `resume <native-thread-uuid>` requests Codex's native startup resume
  against the managed app-server. Verified CLI builds include 0.172.0
  and 0.173.0. The host checks the selected thread and policy before
  enabling remote control. Run it from the
  thread's original project directory and select the DeskHelm permissions
  matching the thread. The UUID comes from Codex. DeskHelm's `--session-id`
  still supplies the prefix for the separate Bridge session key.

The relay is `tools/run-with-pty.py`, so the host runs from a source checkout.

## App-Server Behavior

Codex CLI 0.172.0 rejects native remote `/resume` when the TUI receives
permission flags. DeskHelm selects the launch policy when the app-server
creates a thread. On resume, Codex restores the saved policy. The proxy
checks the reported permissions, approval policy and workspace before
confirming the selection. The TUI shows an error when the policy differs or
Codex cannot identify an equivalent workspace-write profile. The adapter
subscribes only to a confirmed selection. [Codex 0.172.0 TUI source](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/tui/src/app/config_persistence.rs)

Codex may display read-only history while another app owns the thread or
when its model provider cannot resume. Those resume errors retire the
previous DeskHelm target immediately. A successful native retry opens a
new target, and browsing history never opens one. [Codex 0.172.0 resume handling](https://github.com/openai/codex/blob/rust-v0.172.0/codex-rs/tui/src/app/resume_preparation.rs)

Use the native ID with `deskhelm codex resume <thread-id>` at startup,
`/resume <thread-id>` inside the managed TUI, or `codex resume <thread-id>`
in a plain terminal. In the 0.172.0 field
check, a new blank TUI waited for its first native prompt before mobile
controls became available. On a compatible saved thread the controls
became available after resume. Each selection gets a fresh Bridge key.
Use `deskhelm sessions` for that key. [Binding contract](../../docs/decisions/0047-codex-native-thread-bindings.md)

Observed with Codex CLI 0.166.0:

- The adapter attaches directly to the one loaded thread, so a new empty TUI
  can be identified before its first rollout exists. It retries bounded
  `thread/resume` calls until its own connection is subscribed. Only a resume
  result, a server request, or turn events on that connection prove the
  subscription; `turn/start` and `thread/status/changed` reach every
  connection and do not.
- Before the first user message, `thread/resume` reports that no rollout
  exists. That is retried only for a discovered thread; an explicit thread
  failure stays fail-closed.
- One positively identified ephemeral internal thread is ignored. Several user
  threads need an explicit selector.
- The `/resume` picker may use one extra short-lived TUI connection. After it
  confirms a thread, the adapter attaches to that thread.
- A subscribed adapter also receives each approval request the TUI receives;
  with the proxy it ignores that copy.
- A user message arrives as `item/started` and `item/completed` and counts
  once, at `item/completed`. A prompt DeskHelm accepted is published once, and
  the matching vendor echo is not published again (ADR 0042).
- A steer that fails because no turn is active starts one turn with the same
  prompt (ADR 0041). Any other rejected steer becomes a system notice and does
  not end the turn.
- Only a prompt sent with `steer` uses `turn/steer`. Any other prompt only
  starts a turn: while one runs or is being submitted, it is undelivered and
  waits in the Bridge's queue until the turn ends (ADR 0059).

## Approvals

Command, file, and permission approvals travel on the TUI's original JSON-RPC
response channel through the proxy. A keyboard answer clears DeskHelm's
record; a DeskHelm answer suppresses the later TUI response for that request.
Proxy disconnect, expiry, or capacity fails closed without inferring a
decision, and excess approvals stay answerable from the keyboard. A permission
approval grants only the requested subset for the current turn and is never
persisted. Approval summaries are fixed; the command, the paths of the item
an approval names, or Codex's reason travel as operator-only detail
(ADR 0045).

The `waitingOnApproval` thread status alone is notification-only attention
with no request id; the proxy supplies the real request.

## Questions

Codex 0.177.4 opens “Implement this plan?” locally in the TUI. After a
live `plan` item and successful turn completion, Web and Android show the
three choices as a terminal reminder. The app-server does not report the
picker opening or closing. The reminder never sends input or blocks a turn.

Web and Android can answer both kinds of Codex questions (ADR 0046),
including in shell-launched sessions with `--yolo`. Each
`item/tool/requestUserInput` answer goes back by question ID on the
original JSON-RPC channel. Shell launches share the TUI connection, so
a keyboard answer closes the card and a late second response is suppressed.
A group containing a secret stays in the TUI. A plain prompt can answer a
single blocking question.

The `request_user_input_async` tool does not wait. Its `agentMessage` carries
`questions`, and DeskHelm shows them as a card in place of that message,
answerable for an hour, also after its turn. A DeskHelm answer is the user
message the TUI would send: a `<send_user_message_question_reply>` JSON list
that names each question as `[tool, call id, index]`, steering the active
turn or starting one. Codex CLI 0.166.0's TUI then takes the question off its
queue and shows the answer as its own. An answer chosen in the TUI
(`shift+←`, then Enter) resolves the card with that answer, and the wrapper
is never shown.

## Catalog and Configuration

The host pushes its catalog (models, MCP status, and skill names) when its
thread attaches, after a turn at most once a minute, and after a model choice.
The Bridge caches it, so a catalog query never waits for the host. A
`configure` command stores a model and reasoning effort for the next
`turn/start`, but only after a catalog read from the last 110 seconds;
otherwise it is undelivered and a fresh read starts. It never writes Codex
configuration.

## Limits and Evidence

The app-server WebSocket transport is experimental, so this integration is
Alpha-only. DeskHelm does not inject terminal keystrokes and cannot attach to
an unrelated plain `codex` process.

本机 TUI 请求和 app-server 回显各限 16 MiB，包含 Base64 和 JSON 开销，
多图按整帧计算。超限不会自动重发。Bridge 帧仍限 1 MiB，图片快照单张
仍限 8 MiB。[ADR 0072](../../docs/decisions/0072-codex-image-frames.md)

Schema-derived synthetic JSON-RPC fixtures for locally inspected Codex CLI
0.149.0 live under `tests/fixtures/adapters/codex-app-server-v2/`, and
synthetic replay transcripts under `tests/fixtures/replay/codex/`. The
protocol follows the official Codex app-server contract:
<https://learn.chatgpt.com/docs/app-server>.
