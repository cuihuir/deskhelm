# DeskHelm Protocol v2

Status: the only DeskHelm protocol since 0.1.0 (ADR 0043), implemented by
`bridge/deskhelm_protocol` and `bridge/deskhelm_core`. DeskHelm 0.2.0 changed
it without compatibility with 0.1.0 (ADR 0044, ADR 0045), and 0.3.0 added
questions and answers (ADR 0046). Version 0.4.0 adds native selection bindings,
read-only presence and operator attachment references (ADRs 0047, 0052 and
0053). The user Bridge listens on
`$XDG_RUNTIME_DIR/deskhelm/bridge.sock`, or `/tmp/deskhelm-<uid>/bridge.sock`
without `XDG_RUNTIME_DIR`. Hosts start it on demand, and
`deskhelm bridge [--socket PATH]` runs it in the foreground.

## Framing

- One local Unix stream socket, mode owner-only. A lock file next to it keeps
  one Bridge per socket. On Windows the path names a file with a loopback port
  and a key; both ends prove that they hold the key before `hello` (ADR 0079).
- Each frame is one UTF-8 JSON object followed by `\n`, at most 1 MiB, with a
  string `type`.
- The first frame must be `hello`, within 5 seconds. A malformed frame gets
  an `error` frame and the connection closes.

## Handshake

```json
{"type": "hello", "protocol_version": 2, "role": "client", "client_id": "web", "tier": "operator"}
{"type": "hello_ok", "protocol_version": 2, "connection_id": "…", "instance_id": "…"}
```

`role` is `host` or `client`. A host has no `tier`. A client's `tier` is
`operator`, `voice`, `device`, or `observer`. `instance_id` changes whenever
the Bridge restarts; ids it issued before are then unknown.
An observed host sends `presence_only: true` in `hello` and requires the same
field in `hello_ok` before opening a session. The capability in `session_open`
must match the host's declaration, which defaults to `false`.

Refusals use `{"type": "error", "code": "…", "message": "…"}` and close the
connection. Codes include `protocol_violation`, `unsupported_version`,
`capacity`, `already_active`, `not_permitted`, `handshake_timeout`, and
`invalid_frame`.

## Hosts

A host connection opens exactly one session. The connection is its lease.

```json
{"type": "session_open",
 "session": {"agent_id": "grok", "session_id": "local-…", "project_id": "demo"},
 "runtime": {"adapter_id": "…", "adapter_version": "…", "runtime_name": "…", "runtime_version": "…"},
 "capabilities": {…},
 "open_requests": [{"provider_ref": "…", "kind": "approval", "summary": "…", "expires_at": 0, "answerable": true, "detail": "…"}]}
```

The answer is `session_open_result` with `status` `opened` or `rejected`. A
session that is still active on another connection is rejected with
`already_active`. A disconnected session may be reopened; its approvals are
rebuilt from `open_requests` with new approval ids and announced to the
operator again. An entry may carry `detail`, `questions`, and `blocking` as
in `request_opened`.

`capabilities` describes what the vendor really does, and the Bridge enforces
it:

| Field | Values |
|---|---|
| `version` | integer ≥ 1 |
| `steer` | boolean, true when the vendor can take a prompt into the turn it is running |
| `interrupt` | boolean |
| `approvals` | `answerable`, `notify_only`, `none` |
| `approval_overflow` | `decline`, `native_ui` |
| `user_input` | `answerable`, `native_ui`, `none` |
| `resume` | boolean |
| `configure` | subset of `["model", "effort", "access"]` |
| `catalog` | subset of `["models", "mcp", "skills"]` |
| `presence_only` | optional boolean, defaults to `false` and omitted when false |
| `prompt_attachment` | optional boolean, true when the host accepts an attachment reference on submit |

`presence_only: true` opens an observed lease for a native session whose
presence is known. The lease carries no open requests, effects or facts except `session_info` and
can send `session_close`. Commands targeting it return `unsupported` when
otherwise permitted for the client tier. A lease cannot change its mode after
opening. An observed lease cannot replace a disconnected session.

### Facts

`{"type": "fact", "seq": n, "kind": "…", "meta": {…}, "content": {…}}`.
`seq` starts at 1 and increases by one; a gap closes the connection. A `message`
or `tool` that a host restores to a new Bridge carries an optional `occurred_at`,
in milliseconds, so it keeps its time; the Bridge stamps every other event itself
and never accepts a later time than its own. `meta`
is content-free and may reach every tier. `content` reaches only the operator
interaction stream.

| Kind | `meta` | `content` |
|---|---|---|
| `session_info` | — | `mode` (foreground/background), `title` (0–128 printable characters), `status` (busy/idle/waiting/unknown) |
| `status_line` | — | `text` (at most 512 printable characters and line feeds; empty clears it) |
| `ready` | — | — |
| `turn_started` | `turn_ref`, optional `command_id` | — |
| `message` | `message_ref`, `role` (`user`, `assistant`, `system`), `phase` (`delta`, `complete`), optional `command_id` | `text`, optional `images` on completion |
| `tool` | `tool_ref`, `label`, `phase` (`start`, `output`, `complete`), on `complete` a `status` (`completed`, `failed`, `declined`), optional `exit_code`, `stream`, `replace` | `text`, optional `images` on completion |
| `agent` | `agent_ref`, optional `parent_ref`, `status` (`running`, `completed`, `failed`, `interrupted`) | optional `name`, `role` (0–128 printable characters), `task` (at most 8 KiB) |
| `request_opened` | `provider_ref`, `kind` (`approval`, `input`), `summary`, `expires_at`, `answerable`, optional `blocking` (default true) | optional `detail` (at most 8 KiB) and, for an input, `questions` |
| `request_resolved` | `provider_ref`, `by` (`native`, `deskhelm`, `cancelled`, `expired`) | optional `answers` |
| `turn_terminal` | `status` (`completed`, `interrupted`, `failed`), optional `failure`, `reusable`, `turn_ref` | optional `message` |
| `status` | `attention` (boolean) | — |
| `catalog` | — | `catalog` object, at most 256 KiB |
| `capabilities` | `capabilities` (a full matrix) | — |
| `session_ended` | `reason` | — |

`session_info` is an operator-only interaction, not a transcript item. Keep only the latest
per lease outside the rolling window. HTTP projects it on the session row. It never
changes identity, authority, activity, ordering, focus or turn state (ADR 0066).
`status_line` follows the same rules and carries the output of the user's Claude Code status
line command (ADR 0073). An observed lease cannot send it.

`agent` names a subagent of the session. `message` and `tool` facts may carry its
`agent_ref` in `meta`, and then belong to that subagent. Its first fact must be `running`; the
Bridge ignores an end or activity of a subagent it does not hold. A later fact keeps the
name, role and task it omits, and a finished subagent may run again. The Bridge keeps up to 16
per session, each with its own window of 100 events and 128 KiB, and drops an ended one first.
Operators receive `agent` and `agent_removed` interactions, and `agent_ref` on the
subagent's own events. None of these change the session's activity, turn, queue or outcome
(ADR 0074). When a session reopens, subagents that ran are `interrupted` until its host names
them again.

An `output` fact's text extends the tool's output; with `replace: true` it
replaces it, for a vendor that reports the whole output each time. A `start`
fact's text is the tool's command line or paths. A `complete` fact states how
the tool ended: `completed`, `failed`, or `declined` when a person or policy
refused it before it ran. Only a `complete` fact has a status. `exit_code`
comes only from the vendor, and error output alone is not a failure.

A `capabilities` fact replaces the matrix once the driver knows what its
vendor allows, for example after the vendor handshake.

`summary` and `label` must be content-free: a tool kind or a bare tool name,
never a command line or a path. A request's `detail` says what it would do,
such as the command line, paths, or URL it would allow, so it is content and
never part of `meta`.

An input request's `questions` (at most 8) each have an `id`, a `title` of at
most 1 KiB, an optional `header`, up to 16 `options` with a `label` and an
optional `description`, `other` when a free-text answer is allowed (always
when there are no options), and `secret`. Optional `multi` (default false)
allows selection of several options. `answers` maps each question id to a
list of up to 16 nonempty answers of at most 4 KiB each. A Claude group
requires every question id, with selected labels in display order followed
by the optional written answer ([ADR 0063](../docs/decisions/0063-claude-operator-questions.md)).
A request that is not `blocking` lets the
vendor go on without the answer: its turn keeps working, and it outlives its
turn. `failure` is one of `provider`,
`usage_limit`, `auth`, `protocol`, `transport_lost`, `process_exit`, or
`timeout`.

### Effects

The Bridge asks the host to act:

```json
{"type": "effect", "effect_id": "e-…", "kind": "submit", "payload": {"command_id": "…", "text": "…"}}
```

| Kind | Payload besides `command_id` |
|---|---|
| `submit` | `text`, optional `attachment`, `"steer": true` when the prompt joins the running turn |
| `interrupt` | — |
| `respond` | `provider_ref`, `decision` (`approve`, `reject`) |
| `answer` | `provider_ref`, `answers` |
| `configure` | `model` and/or `effort`, or `access` alone |

The host answers every effect promptly with
`{"type": "effect_result", "effect_id": "…", "outcome": "accepted"}`.
`undelivered` means nothing reached the vendor. `unsupported` means the
vendor cannot do it. Effect handling must not block.

A `submit` without `steer` only starts a turn: while the vendor runs one, the
host answers `undelivered` and the Bridge keeps the prompt queued. With
`steer`, the prompt joins the running turn, or starts a turn when none runs. A
queued prompt's `submit` names the `command_id` it was submitted with, so its
user message correlates as any other prompt's (ADR 0059).

`session_close` ends the session and the connection.

## Clients

### Subscriptions

`{"type": "subscribe", "stream": "console"}` returns a snapshot:

```json
{"type": "snapshot", "stream": "console", "instance_id": "…", "seq": 12,
 "state": {"focus": null, "sessions": [SessionView, …]}}
```

and then `delta` frames with `seq` increasing by one and a list of
`changes`: `{"op": "session", "session": SessionView}`,
`{"op": "session_removed", …key}`, or `{"op": "focus", "focus": key|null}`.
A session appears in a delta only when its view changed, so a streaming
reply sends no console deltas.
A client that saw `seq` from the same `instance_id` may send
`"after": {"instance_id": "…", "seq": 12}` and receives only the missed
deltas when the Bridge still holds them, otherwise a snapshot.

A Bridge advertising `"subscribe_ack": true` in a client's `hello_ok`
accepts `"confirm": true` on a subscription. It queues
`{"type":"subscribed","stream":"interaction"}` (or `"console"`) after
that subscription's complete initial replay. Clients request confirmation
on their final subscription and enable controls after processing it. With
an older Bridge, the interaction snapshot supplies the replay count, and a
console-only client requests a fresh snapshot before enabling controls.

A `SessionView` carries the key, `runtime`, `capabilities`, `lifecycle`
(`active`, `disconnected`), `activity` (`starting`, `idle`, `working`,
`waiting_approval`, `waiting_input`, `observed`; a question that is not blocking reads
`waiting_input` only once no turn runs), `turn_id`, `last_outcome`,
`approvals` (each with `approval_id`, `kind`, `summary`, `expires_at`,
`answerable`, and optional `dismissible` for non-blocking input only),
`attention`, `opened_at`, `catalog_rev`, which counts the
catalogs the host has pushed (0 before the first), so a client knows when to
query the catalog again, and `queued`, the number of prompts waiting for the
session's turn to end.

`{"type": "subscribe", "stream": "interaction", "sessions": [key, …]}` is
for the operator tier only; `sessions` is optional. The Bridge answers with
`{"type": "snapshot", "stream": "interaction", "seq": n, "events": count}`,
replays each session's recent window as `interaction` frames with
`"replay": true`, and then sends live `interaction` frames. The window is
bounded per session (200 events, 256 KiB), held in memory only, never
written to disk, and dropped when the session ends. A message's `complete`
fact carries its whole text, even after deltas, so the window drops that
message's deltas once it completes and a long streamed reply cannot push
earlier activity out. Interaction events keep
the v1 `InteractionEvent` shape; a tool event carries its fact's `status`.
`approval_request` and `user_input_required` events carry the request's
`detail` and name the Bridge approval id as `request_id`; a
`user_input_required` event also carries `questions`, `expires_at`,
`answerable`, and `blocking`. Console tickets never carry a detail or
questions. When an approval ends, an `approval_resolved` event names its
`request_id` and `by` (`deskhelm`, `native`, `cancelled` when its turn ended,
or `expired`); a DeskHelm decision adds `decision` and, if its delivery is
unknown, `"unknown": true`. When an input request ends, an `input_resolved`
event does the same and carries the `answers` when they are known, given
through DeskHelm or in the vendor's own interface. A request dropped because
its host left gets no event; a reopened host reports it again under a new
id.

A prompt that waits in the session's queue is announced by a `prompt_queued`
event with its `text` and `"attachment": true` when it carries one; when it
leaves the queue, a `prompt_unqueued` event names its `outcome`: `delivered`,
`steered` (sent into the running turn), `withdrawn`, `undelivered`,
`unsupported`, or `unknown` when it may have reached the vendor. Both
correlate by the prompt's `command_id`. A subscriber receives the
`prompt_queued` event of every prompt still waiting, even after the window
has let it go.

### Commands

```json
{"type": "command", "command": {"command_id": "…", "kind": "approve",
 "agent_id": "…", "session_id": "…", "project_id": "…",
 "issued_by": "web", "issued_at": 0, "expires_at": 0,
 "idempotency_key": "…", "payload": {"approval_id": "a-…"}}}
```

| Kind | Payload | Tiers |
|---|---|---|
| `focus` | — | operator, device |
| `submit_prompt` | `text`; operator may also supply one `attachment` reference on a capable host; optional `steer` (boolean) | operator, voice |
| `withdraw_prompt` | `prompt_id`, the `command_id` of a queued prompt | operator |
| `steer_prompt` | `prompt_id`, the `command_id` of a queued prompt | operator |
| `interrupt` | — | operator, device |
| `approve`, `reject` | `approval_id` | operator, voice, device |
| `answer` | `approval_id` of an input request, `answers` by question id | operator |
| `dismiss_input` | `approval_id` of a non-blocking input request | operator |
| `configure_session` | `model` and/or `effort`, or `access` alone | operator |

`issued_by` must equal the client's `client_id`. Every valid command gets one
`command_result` with `command_id`, `status` (`accepted`, `rejected`),
`code`, and `duplicate`. A dispatched command is answered only after the
host's `effect_result`. An `answer` that names a question its request did not
ask is `invalid_command`; one for a session whose `user_input` is not
`answerable` is `unsupported`.

Only offer manual dismissal when the ticket advertises `dismissible: true`.
The Bridge accepts `dismiss_input` for an unexpired non-blocking input with
no answer in flight, even if the native terminal owns the answer. It returns
`dismissed` and publishes `input_resolved` with `by: "dismissed"` and no
answers. No effect goes to the host. Within a session the Bridge remembers
up to `MAX_OPEN_REQUESTS` dismissed provider references and their original
expiry times in memory to suppress duplicate announcements on reconnect.

A `submit_prompt` without `steer` waits in the session's queue while the
session cannot start a turn: a turn runs, an approval, a blocking question or
attention holds the agent, the session is starting, or another prompt is on
its way. It is answered `queued` at once. The Bridge sends the oldest waiting
prompt when the session can start a turn, one at a time. A prompt the host
answers `undelivered` waits again: a queued one is tried again after 2, 4, 8,
16 and 30 seconds, at most six times in a row while no turn starts, and then
leaves as `undelivered`; a direct one joins the queue first and is answered
`queued`. A queued prompt that may have reached the vendor is never sent
again. `withdraw_prompt` takes a waiting prompt out of the queue, and
`steer_prompt` sends it into the running turn on a session with `steer`; a
prompt already on its way can do neither. A `submit_prompt` with `steer`
skips the queue. Waiting prompts are reported `undelivered` when their host
leaves (ADR 0059).

| Code | Meaning |
|---|---|
| `focused`, `dispatched`, `queued`, `withdrawn`, `dismissed` | accepted |
| `queue_full` | the session already holds eight waiting prompts |
| `prompt_not_queued` | the named prompt is on its way or no longer waits |
| `expired`, `issuer_mismatch`, `invalid_command` | the envelope is wrong |
| `idempotency_conflict`, `idempotency_capacity` | the receipt table refused it |
| `target_not_found`, `target_inactive` | no active session has that key |
| `not_permitted` | the client's tier may not send it |
| `unsupported` | the session's capabilities exclude it |
| `approval_not_found`, `approval_already_decided` | the approval id is unknown, expired, decided, or of the other kind |
| `undelivered` | the host proved nothing reached the vendor |
| `dispatch_failed` | the outcome is unknown: no receipt within 5 seconds or the host left |

Receipts are scoped by `issued_by + idempotency_key` and fingerprinted with
SHA-256. A duplicate of a dispatching command waits for the first result. A
retry must repeat the complete command. `undelivered`, `unsupported`,
`queue_full`, and `prompt_not_queued` results are not retained, so the same
command may be sent again; an approval stays pending. Every other result is retained for at least five minutes, and
an approval counts as decided. Approvals are never retried automatically.

### Queries

`{"type": "query", "query_id": "…", "query": "catalog", "session": key}`
returns `query_result` with `status` (`ok`, `unavailable`, `not_permitted`)
and the session's cached `catalog`. Only the operator tier reads catalogs.
A catalog with `settings_scope: "vendor_default"` comes from an agent that
applies `configure_session` to the whole session and keeps it for new
sessions; without it, a choice applies to the session's later turns only.

## Lifecycle and bounds

- Focus changes only by an explicit `focus` command on an active session with
  controls, and clears when that session disconnects or ends.
- When a host connection closes, its session becomes `disconnected`, its
  approvals are dropped, and in-flight effects answer `dispatch_failed`. A
  disconnected session is removed after two minutes unless a host reopens it.
  During that interval operator surfaces show 正在重连, keep the available
  window visible and disable controls. A host may drop its socket without
  sending `session_close` on temporary loss of native proof. Only the same
  verified selection may reopen that key. Unsent effects from the old
  connection must not be forwarded on the new one. A Bridge restart loses
  the window.
  An observed session is removed immediately when its host disconnects.
- Expired requests leave the console on the next tick. When a turn ends, its
  open requests are cancelled, except those that are not blocking.
- Defaults: 32 managed sessions, 12 observed sessions, 32 managed host
  connections, 12 observed host connections, 16 clients, 64 total connections, 1024
  receipts, 16 approvals per session, 8 waiting prompts per session, 512 queued
  live frames per connection. A subscription's replay does not count, since the
  interaction window bounds it. A full outbound queue closes that connection;
  the client resubscribes.

## Session images (ADR 0065)

Only completed message and tool content can include `images`, a list of 1–8
objects with `ref` (64 lowercase hex digits), `name` (plain filename up to
255 characters), `media_type` (image/png, image/jpeg, image/webp or image/gif),
`bytes` (1–8388608), and optional `source` (`deskhelm-image:` plus that ref)
for a rewritten Markdown destination. The operator interaction payload retains
these fields. No image data, local paths or upload handles travel in them.

### 当前线程权限（ADR 0070、0071）

仅 operator 可单独发送 `access`：Codex 接受 `read-only`、`workspace` 或 `full`；Claude 受管流接受 `default`（厂商默认审批，非只读）或 `full`。要求空闲、无排队和待处理请求。HTTP `actions.configure_session.access_enabled` 表示当前可操作性；宿主复核。`dispatched` 不确认生效，operator catalog 的 `access` 只取厂商确认值或 `pending`、`unknown`；缺省不提供入口。
