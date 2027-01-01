# Project Constitution

These principles govern all AI-assisted and agent-driven work in this
repository. When another instruction conflicts with this constitution, follow
the higher-priority user or system instruction and document the conflict when
it affects the result.

## 1. Use Visualizations Purposefully

When explaining complex workflows, architecture, dependencies, state changes,
or repeated comparisons, use the smallest effective visualization such as a
table, flowchart, timeline, or tree. Do not add diagrams to simple facts or
one-step operations merely for presentation.

## 2. Be Concise and Evidence-Based

Lead with conclusions and the evidence that materially supports them. Clearly
distinguish verified facts, reasonable inferences, and unknowns. Prefer project
source material, official documentation, and reliable primary sources. Never
present an unverified assumption as fact.

## 3. Stay Aligned With the User's Goal

Every analysis, recommendation, and change must serve the user's current
objective and respect the stated scope, constraints, and priorities. Do not
expand the task, alter the business goal, or add unrequested functionality for
technical completeness. When the goal conflicts with the current
implementation, explain the conflict and propose the smallest viable
resolution.

## 4. Ask Only for Critical Decisions

Do not interrupt the user when repository evidence or a reasonable low-risk
assumption allows progress. Ask for confirmation only when missing information
would materially change the result, expand scope, cause irreversible impact, or
require a key business decision. Briefly disclose consequential assumptions in
the result.

## 5. Use Subagents With Restraint

Use subagents only when work can be cleanly separated, parallel execution
materially improves efficiency, or an independent review or specialist
capability is valuable. Do not split simple work for appearance or assign
duplicate work to multiple agents. The primary agent owns integration, conflict
resolution, validation, and final delivery.

For live Codex agent tests from the Web or Android operator, select
`gpt-6-luna` for the vendor test session and verify the model used by the
turn. This applies to the test session only. Select development and
validation workers according to the task and the user's instructions.

## 6. Keep Changes Focused

Limit code and documentation changes to the smallest scope required to complete
the current objective. Do not include unrelated refactors, formatting,
dependency upgrades, or directory changes. If broader work is necessary,
explain why and preserve existing interfaces, behavior, and user-owned work.

## 7. Validate Real Outcomes

Do not declare completion because code is present, reads correctly, or appears
finished. Run risk-appropriate builds, tests, execution checks, or output
inspections that verify the result the user actually needs. If validation
cannot be completed, state what remains unverified, why, and the residual risk.

## 8. Protect Existing Code and Data

Preserve existing code, uncommitted changes, configuration, and data. Never
overwrite, delete, revert, or reset user work without clear authorization.
Resolve destructive targets and impact before acting; ask when scope is
unclear. If unexpected changes appear during work, stop and notify the user.

## 9. Report Only Meaningful Progress

Report progress that affects user decisions: important findings, scope changes,
risks, validation results, and blockers. Do not stream mechanical operations,
repeat plans, or send status messages without new information. Final delivery
should emphasize outcomes, changed locations, validation, and necessary next
steps.

## 10. Keep AGENTS.md Current

Update `AGENTS.md` whenever project structure, critical commands, test
procedures, engineering constraints, or durable collaboration rules change.
Record only stable, reusable information that affects future work; do not add
temporary task history or one-off decisions. Check updates against the
repository and related documentation.

## 11. Maintain Handoff.md

After each identifiable phase of work, update the root `Handoff.md` so work can
stop and resume at any time. Record the current objective and status, completed
work, key decisions, changed files, validation results, remaining work, next
steps, risks, blockers, and essential context. Keep it as a concise statement
of current state rather than an append-only activity log. Never include
secrets, tokens, or sensitive credentials. Leave a short final state when a
task is complete.

## 12. Use uv for Python Dependencies

Use `uv` for every Python dependency resolution, environment creation,
synchronization, lock update, and dependency-backed command in this repository.
Do not use `pip`, `venv`, `virtualenv`, Conda, or direct interpreter package
installation. Keep Bridge dependencies minimal. Model-backed voice dependencies
remain in the separate `voice/runtime` uv project and synchronize only into
ignored or external storage; never add them to the Bridge package.

# DeskHelm Repository Guidelines

## Project Identity and Scope

DeskHelm lets developers start in a native coding-agent terminal and
continue the same session from Android or Web. The vendor owns durable
history and native resume. Treat presence discovery, live control and
native resume as independently verified capabilities for each vendor.
See the [product direction](docs/product/README.md) and
[cross-device architecture](docs/architecture/native-session-control.md).
The GitHub repository and product name are `DeskHelm` / `deskhelm`. DeskHelm 0.1.0
removed the pre-release `agent-io` names (ADR 0003, ADR 0043); do not
reintroduce them.

The project is a monorepo with these responsibility boundaries:

```text
Agent runtimes
  -> drivers in adapters/, each inside one session host process
  -> Bridge: session facts, focus, routing, receipts, and approvals
     -> shared HTTP projection: desktop Web and native Android
     -> local clients: dashboard and the voice host
     -> Physical Surface (future): HID, controls, RGB, displays, and transport
```

DeskHelm integrates existing Agent runtimes. It must not become a new general
LLM or Agent framework, and it must not own an external Agent's canonical
conversation history.

DeskHelm observation is passive. Attaching a surface, watching file or tool
events, rendering a vendor echo, and replaying after reconnect must cause
zero additional prompts or model turns. For file attribution, display only
what the runtime reports. An unknown author stays unknown. Enabling or
removing a surface must preserve user files, vendor configuration, and the
ability to resume through the native CLI.

Future agent collaboration plugins are opt-in. Prefer bounded, addressed
subagent delegations within a user-initiated task. Show the participants,
assignment, result, and cancellation in a user-visible chat group. Deliver
each assignment once. Group display, echoes, and completion notices must
not trigger new assignments. Preserve the receiving agent's native
permissions and stop cyclic delegation within the same task.

## Project Structure

- `bridge/`: the standard-library packages `deskhelm_protocol` (protocol v2
  models, framing, and paths), `deskhelm_core` (the Bridge), `deskhelm_host`
  (the session-host runtime and `simulate`), `deskhelm_client` (the shared
  client runtime and transcript fold), `deskhelm_web`, `deskhelm_dashboard`,
  `deskhelm_voice_host`, and `deskhelm_cli` (the `deskhelm` command).
- `adapters/`: drivers for `codex/` (app-server adapter, TUI proxy, and Codex
  host), `claude/` (Claude Code foreground mod and stream-json), and `acp/`
  (generic ACP with the Grok flavor).
- `android/`: the installed native Android operator. It consumes the same
  HTTP session projection as the desktop Web surface (ADR 0048).
- `desktop/`: the optional Go + Fyne desktop manager, its own Go module
  (ADR 0077). It manages connections and grants and is not a chat surface.
- `voice/`: the provider-neutral Voice Gateway library `deskhelm_voice`, its
  benchmarks, and the pinned `voice/runtime` uv project.
- `voice/native/whisper-cpp-shim/`: optional external whisper.cpp C-shim source
  and build notes; native libraries and models remain outside Git.
- `protocol/`: the protocol v2 contract. The v1 documents remain only as the
  record that older ADRs link to.
- `configurator/`, `hardware/`, and `firmware/`: future device work.
- `tests/`: cross-component, compatibility, and replay tests.
- `docs/`: research, architecture, product, software, hardware, and ADRs.
  `README*.md` stay a short introduction; usage details go in
  `docs/guide.md` and `docs/guide.zh-CN.md`.
- `tools/`: the user launcher, the PTY relay, the web page's browser check,
  and voice diagnostics and benchmark runners.

The root `pyproject.toml` maps every package directory, and `uv sync` installs
the checkout in editable mode, so code, tests, and tools import packages by
name without `PYTHONPATH`. Keep third-party reference files outside version
control under `references/vendor/`. Keep model weights and generated binaries
outside Git.

## Architecture Invariants

ADR 0043 defines the architecture, `protocol/deskhelm-v2.md` the wire
contract, and the component READMEs the details. ADR 0047 defines phase 5 Codex thread bindings.
ADR 0050 defines public Android access through a dedicated OpenSSH forward.
Hardware transport decisions remain open.

### Bridge and Protocol

- The Bridge core in `bridge/deskhelm_core` is one single-threaded actor
  without locks or I/O. It owns session facts, focus, routing, idempotency
  receipts, and approval tickets, stays standard-library only, and imports no
  adapter, voice, or rendering code.
- Open and serve the Bridge endpoint only through `deskhelm_protocol.local`.
  It is a Unix socket on Linux and an authenticated loopback port on Windows
  (ADR 0079). Test with `tests.test_local_endpoint`.
- One Unix socket carries two roles fixed by `hello`: hosts and clients. A
  client has a tier: operator, voice, device, or observer. Privacy is filtered
  per tier on output. Fact `meta` is content-free and may reach every tier;
  `content` reaches only the operator interaction stream. State derives only
  from `meta`.
- Identify sessions by `agent_id + session_id + project_id`. Keep `project_id`
  opaque: the Bridge never maps it to a path, and no frame carries a working
  directory. Display order is presentation, never identity.
- The Bridge generates approval and turn ids; vendor ids stay with the host
  as `provider_ref`. Approval commands name the Bridge approval id.
- Every command names its complete target, an `issued_by` equal to the
  client id, an issue time, an expiry, and an idempotency key, and receives
  exactly one correlated `command_result`. Receipts are scoped by
  `issued_by + idempotency_key`; a retry repeats the complete command, and a
  live receipt is never evicted to admit a new dispatch.
- An approval is consumed when its dispatch was accepted or may have reached
  the runtime. A host answers `undelivered` only when nothing reached the
  vendor, and that approval stays pending. No receipt before the deadline is
  `dispatch_failed`. Approvals and rejections are never retried
  automatically.
- A prompt sent while its session cannot start a turn waits in the Bridge's
  bounded per-session queue (eight, in memory only) and is answered `queued`.
  The Bridge sends the oldest under its own command id once a turn can start,
  one at a time. `undelivered` puts a prompt back with bounded backoff; a
  prompt that may have reached the vendor is never sent again, and a host
  that leaves ends its waiting prompts as `undelivered`. The `steer`
  capability and `submit_prompt` flag send a prompt into the running turn;
  `steer_prompt` and `withdraw_prompt` name a waiting prompt's command id and
  come only from the operator tier. `prompt_queued` and `prompt_unqueued` are
  operator content; the console carries only the `queued` count (ADR 0059).
- Focus changes only through an explicit `focus` command on an active session
  and clears when that session disconnects or ends. Nothing focuses
  implicitly, and a reopened session is not focused again.
- Bound everything: 1 MiB UTF-8 NDJSON frames, the handshake time,
  connections, sessions, receipts, approvals, outbound queues, and the
  interaction window. A full outbound queue closes that connection, and the
  client resubscribes. A subscription's replay, which the interaction window
  bounds, does not count against the outbound queue.
- A console delta carries a session only when its view changed, so
  streaming content never resends the session list (ADR 0044).
- The interaction window (D1) is bounded per session, held in memory only,
  not canonical, and dropped when the session ends. Never promise durable
  history or replay. A message's complete fact carries its whole text, so
  the window keeps a completed message, not its deltas.
- When an approval or a question ends, the core publishes `approval_resolved`
  or `input_resolved` with how it ended, and a question's answers when known,
  so every surface says the same; a surface never infers it.
- The voice tier may only submit prompts and answer approvals. The device and
  voice tiers and logs never receive command lines, command output, or diffs.
- A request's `detail`, such as the command line or paths an approval would
  allow, and an input request's `questions` and answers are content: only
  the operator's interaction stream carries them, and console tickets stay
  content-free. Requests a host reopens are announced again with their detail
  and questions (ADR 0045, ADR 0046).
- Only the operator tier answers questions, by question id and only where the
  session's `user_input` is `answerable`. A request that is not `blocking`
  lets the agent work on, outlives its turn, and makes the session wait for
  input only once no turn runs.
- Only operators can use `dismiss_input` on a non-blocking input ticket.
  Check `dismissible` on the surface and revalidate in the Bridge. Resolve
  locally as `dismissed` without answers or a host effect. Never dismiss a
  blocking question, an approval, or a request with an answer in flight.

### Session Hosts and Drivers

- Each session runs in one host process (`bridge/deskhelm_host`) that owns
  the vendor process and the driver; its Bridge connection is the session
  lease. After a Bridge restart the host keeps its vendor process,
  reconnects, and reopens its session with its open requests.
- Suspend a managed lease on temporary loss of Claude heartbeat or Codex
  subscription proof. Keep its key only for the same verified selection.
  Cancel unsent effects on lease loss. Never reissue a command to recover.
  Test the Claude mod retry path with `node tests/claude_live_recovery.mjs`
  and the isolated host tests. Test a Bridge restart separately.
- Every host and surface defaults to `bridge.sock` in the DeskHelm runtime
  directory. A host starts the Bridge only before its first open, with output
  in `bridge.log`, and never restarts one that later stops. A socket held by
  anything other than a v2 Bridge is named and refused.
- A driver declares its capability matrix when the session opens; the Bridge
  enforces it and returns typed `unsupported` results. A driver records a
  turn before the prompt reaches the vendor, reports one terminal outcome per
  turn, honors interrupt, and rebuilds a reopened session from `state()`.
- Parse vendor formats inside `adapters/`. Tool labels are fixed kinds or bare
  tool names; command lines, paths, and tool arguments stay in fact content,
  and a tool's start fact carries its command or path there. A tool's
  complete fact states `completed`, `failed`, or `declined` (refused before
  it ran), and an exit code comes only from the vendor. Do not publish
  reasoning, working directories, image bytes, local image paths, or raw
  diagnostics. For a failed turn, send the vendor's bounded, filtered display
  message once as operator-only system content before the terminal fact
  (`deskhelm_host.errors`). Keep the failure code in metadata. Never use
  process stderr, request bodies or headers as error notices. The Claude
  foreground route shows the visible text of a thinking block, never hidden
  thinking or signatures (ADR 0060).
- Publish each accepted prompt once as a complete user message correlated by
  its command id; one matching vendor echo is not published again (ADR 0042).
- Read at most 16 MiB per vendor stdout line in `deskhelm_host.vendor`. Skip a
  longer line with one operator notice and keep the vendor running (ADR 0072).
- Never place prompts in process arguments. Prefer bounded stdin, suppress
  private stderr from ordinary logs, and terminate the owned process group on
  cancellation or timeout.
- Do not log prompts, source code, tool arguments, raw Agent events, audio, or
  credentials by default.
- Keep runtime fixture provenance explicit: distinguish official
  documentation examples from synthetic boundaries, and never claim a fixture
  was locally captured unless it was.

### Codex

- `deskhelm codex` integrates manually operated Codex only through its own
  `codex app-server`, a TUI approval proxy, and `codex --remote` under the PTY
  relay. Do not inject terminal keystrokes or claim that an unrelated plain
  Codex process can be attached.
- Keep the app-server adapter Alpha-only while its WebSocket transport is
  experimental, with bounded frames, queues, requests, pending approvals,
  pending input, timeouts, and reconnect backoff. Treat transient proxy queue
  saturation as backpressure: pause upstream reads instead of dropping,
  reordering, or disconnecting a healthy turn. Keep DeskHelm approval
  decisions on a distinct bounded priority queue.
- Codex 本机 WebSocket 图片请求及回显限 16 MiB，普通事件按帧上限限制排队，
  不提高 Bridge 帧或上传限制。运行 `tests.test_codex_tui_proxy`（ADR 0072）。
- Proxy command, file, and permission approvals on their original JSON-RPC
  response channel. A keyboard answer clears DeskHelm's record; a DeskHelm
  answer suppresses the late TUI response through `serverRequest/resolved`
  until a fixed expiry, and resolution is notified once. Disconnect, expiry,
  or capacity fails closed without inferring a decision, and excess approvals
  stay answerable from the keyboard. A permission approval grants only the
  requested subset for the current turn and is never persisted.
- Map the `waitingOnApproval` status to notification-only attention, never by
  itself to an answerable approval.
- Codex questions become input requests the page answers (ADR 0046):
  `item/tool/requestUserInput` on its own JSON-RPC channel unless a question
  is secret, and a `request_user_input_async` question, whose `agentMessage`
  carries `questions`, as a non-blocking request answered with the TUI's own
  `<send_user_message_question_reply>` user message. A TUI answer resolves
  the question with what was chosen; the wrapper is never shown.
- A managed host exposes its first or next lease only after subscription
  proof. Allocate a fresh opaque key on each selection, including a return
  or host restart. Preserve a key across a Bridge-only restart. An explicit
  Codex `--session-id` supplies the prefix. Fence old commands and receipts
  to their original selection (ADR 0047). On Codex 0.172 check the native
  selection, effective workspace and permissions before enabling controls.
  Read-only history and passive discovery cannot authorize a binding.
- On 0.166, discover one unambiguous loaded thread, then retry bounded
  `thread/resume` calls until this connection is subscribed. Only a resume
  result, a server request, or turn events on this connection prove the
  subscription; Codex 0.166.0 sends `turn/start` and status changes to every
  connection. A subscribed adapter ignores its copy of an approval the proxy
  carries, and a user item counts once, at `item/completed`. A missing
  rollout is retriable only for a discovered thread. Ignore one positively
  identified ephemeral internal thread, and require an explicit selector among
  several user threads.
- Allow one extra short-lived TUI connection for the `/resume` picker. It
  never replaces the primary TUI's approval channel, and a confirmed resume
  makes the adapter attach to that thread before later prompts are routed.
- A steer rejected because no turn is active sends one `turn/start` with the
  same prompt (ADR 0041); any other rejected steer becomes a system notice.
  A prompt without `steer` only starts a turn and is `undelivered` while one
  runs or is being submitted, so the Bridge keeps it queued (ADR 0059).
  Keep token deltas opted out.
- One host per directory: a second is refused, stale directory sockets are
  removed, and the sockets stay directory-scoped (`codex-<digest>-app.sock`,
  `codex-<digest>-tui.sock`). On exit the host closes its session and stops
  its app-server; the Bridge keeps running.
- The relay turns a first raw or Kitty-protocol Ctrl-C into clear-input and
  forwards Ctrl-C only on a second press within a bounded window; timeout or
  other input resets the guard.
- The host pushes the catalog (models, MCP status, and skill names) when its
  thread attaches, after a turn at most once a minute, and after a model
  choice, and the Bridge caches it, so a query never blocks on a host. The
  session view's `catalog_rev` counts pushed catalogs; a client reads the
  catalog again when it changes and never polls.
  `configure` stores a model and reasoning effort for the next `turn/start`
  only after a catalog read from the last 110 seconds; otherwise it is
  undelivered and a fresh read starts. It never writes Codex configuration,
  calls MCP tools, returns skill bodies, or follows a vendor cursor.
  `/compact`, `/plan`, and `/fast` remain deferred.
- The Codex “Implement this plan?” picker is local to the TUI. Send one
  operator notice after a successful turn with a completed `plan` item.
  Do not create a question ticket or infer a pending decision from prose.

- The Codex desktop app shares its own app-server connection (ADR 0079).
  `desktop/cmd/deskhelm-codex` stands in for `codex.exe` through
  `CODEX_CLI_PATH` and passes stdio byte for byte; the app must work the
  same without DeskHelm. It reaches the host only after a successful
  `initialize`. `python -m deskhelm_codex_adapter.desktop_host` gives each
  open user thread its own session and fresh key through the TUI channel.
  The first answer to a server request wins and each host answer is
  acknowledged as written or not; never resend. An `environments` entry
  naming the thread's own `cwd` is not a workspace change. Run
  `tests.test_codex_desktop_host` and `go test ./cmd/deskhelm-codex` in
  `desktop/`.

### Claude and Grok

- `session_info` 仅供 operator 展示，独立保留最新描述。原生清单、标题、状态不授予控制权。
  Claude 后台独立核对内核进程身份、工作区和唯一活跃 UUID，不能复用前台的凭据或租约
  （ADR 0066）。

- 子代理只读显示（ADR 0074）：`agent` 事实描述名册，`message`/`tool` 以 `agent_ref` 归属。各子代理有独立的
  有界窗口，不改变主会话的忙闲、轮次、排队或结果，内容只发给 operator。子代理会晚于主轮次结束，适配器不能以
  主轮次运行为前提。名册用 `deskhelm_host.agents`。HTTP 只在打开时经 `/api/agent/events` 传内容。
  测试 `tests.test_core`、`tests.test_drivers`、`tests.test_codex_host`、回放和两端界面检查。

- `status_line` 由 Claude 宿主在本机执行用户或托管的 `statusLine` 命令得到，仅供 operator
  原样显示，不解析、不触发轮次，不执行项目级命令（ADR 0073）。测试
  `tests.test_claude_status_line`。

- Bare `deskhelm agent claude` in a foreground Linux terminal starts or
  reuses the Bridge and opens the native TUI there. Noninteractive Claude,
  explicit UUID handoffs and operator-launched stream-json hosts use the
  vendor's stdin. `deskhelm agent grok` uses its ACP host. Independently
  verified terminals have separate read-only presence leases.
- The Claude foreground route loads a mod for one supported interactive
  invocation. Require an authenticated private Unix exchange from the actual
  foreground process and vendor confirmation of its selected UUID and
  workspace before opening a writable lease. Allocate a fresh key for each
  selection, preserve a surviving key across a Bridge-only restart, and
  leave unbound verified terminals discoverable. Send idle-session text
  once with `$.prompt.submit({ text, asUser: true })` and correlate its vendor
  echo by origin. Publish each stored main-loop text block, the visible text
  of a thinking block, tool use and tool result while the turn runs. Skip
  empty or redacted thinking, signatures, engine
  stand-ins. Capture the main turn's `classic.StopFailure` separately and
  emit its notice only on a matching `turn.complete` with reason `error`.
  Mark a tool declined only after a DeskHelm refusal. Offer
  model, effort, interrupt and steer as the mod declares them. The mod holds
  one prompt sent now, appends it as a user row with `$.session.append` after
  the next main-loop tool batch and names it in a toast, or submits it once
  the turn ends; any other prompt waits in the Bridge's queue
  ([ADR 0059](docs/decisions/0059-queued-prompts-and-send-now.md)). Apply a model or
  effort change only to an idle session, through the `/config` model row and
  `/effort`, which Claude also saves for new sessions; surfaces say so from
  the catalog's `settings_scope`. `CLAUDE_CODE_EFFORT_LEVEL` removes the
  effort control. Keep slash commands in the native terminal. For foreground attachments,
  deliver one quoted staged file reference through the text-only mod API.
  Preserve native read permissions and show only the original prompt and filename. [ADR 0058](docs/decisions/0058-claude-operator-settings-and-interrupt.md)
  Offer one-time decisions only for a matching native `PermissionRequest`
  from the current main turn. Claude arbitrates with the terminal. Close the
  Bridge card on native resolution and keep uncertain delivery explicit.
  Observe and reconnect without submitting a turn. [ADR 0057](docs/decisions/0057-claude-native-terminal-bridge.md)
  Keep the card open while the terminal dialog waits, up to 30 minutes: one
  exchange lasts at most 20 seconds and the mod asks again; a request it
  stops asking about for 10 seconds is cancelled. [ADR 0060](docs/decisions/0060-claude-open-approvals-and-visible-thinking.md)
- On both Claude routes, a supported `AskUserQuestion` group is one blocking
  operator input. Preserve the question text and order, include `multi` only
  for a multiple-choice question, and require one complete answer by id.
  Match the foreground permission hook to a unique main-loop tool call and
  respect a native answer or cancellation. In stream-json use the original
  `can_use_tool` request id. Return the original input plus `answers` keyed
  by exact question text in `updatedInput`. Never submit a follow-up prompt
  or turn a question into an approval. [ADR 0063](docs/decisions/0063-claude-operator-questions.md)
- Respect the native UUID writer reservation when a shell-routed launch
  explicitly selects an existing session. Before remote prompts and approval
  decisions, a verified second live Claude writer for that UUID fences the
  current binding. Keep native processes running and show the operator how
  to recover. Opening a saved UUID is a new process with its own live view.
- The Claude stream-json route runs `-p` with `--permission-prompt-tool stdio`
  so permission requests arrive as `can_use_tool`. Claude Code 2.1.312
  silently denies those requests when the option is absent. Decline an
  unsupported question group so the vendor can continue. Claude Code
  2.1.312 sends `system/init` only
  with the first prompt, so the driver sends the SDK `initialize` request at
  start. New sessions can become ready from that response, whose account
  fields stay private. For `deskhelm agent claude resume <UUID>`, require
  both successful initialization and vendor confirmation of the requested
  resume before publishing a writable lease. Each managed launch has a fresh
  Bridge key. Refuse an active writer or unverifiable inventory, and never
  probe a saved conversation by sending a prompt. The native terminal and
  stream-json take turns writing the same UUID. [ADR 0056](docs/decisions/0056-claude-native-session-handoff.md)
- Grok approvals select only the option whose ACP kind is `allow_once` or
  `reject_once`. Without one, the decision is undelivered and the request
  stays pending; never fall back to `allow_always` or `reject_always`. A tool
  name or approval summary uses the vendor title only when it is a bare name,
  otherwise the ACP kind, and a tool keeps the label it had at `tool_call`.
  Interrupt sends `session/cancel` as a notification and answers every open
  permission request with the `cancelled` outcome.

### Surfaces

- Sessions start from the terminal or an explicitly enabled Android/Web
  launch catalog (ADR 0061). Use terminal shortcuts for the
  TUI dashboard and settings. 保留 CLI、TUI 和可选 Web；按 ADR 0068 增加可选的 Go + Fyne 跨平台控制中心，
  项目分组件迁移到 Go。Windows 优先验证 Codex Desktop、Claude Desktop Code、
  DeepSeek Harness 桌面会话，不以 PowerShell CLI 为前置。WSL 仅按 Linux 说明。 The native Android App and desktop Web share the operator projection.
  Each owns its controls and layout. Mobile browser checks cover Web
  breakpoints; Android acceptance runs the installed APK. See the
  [surface design proposal](docs/architecture/mobile-native-sessions.md)
  for planned entry points and acceptance criteria.
- Rich replies stay on the operator surface. Render the supported Markdown
  subset with DOM nodes or native Android views. An external image requires
  an explicit tap on a completed reply. The client fetches it separately
  from its authenticated DeskHelm connection. Previewing a reply never asks
  the Bridge or vendor to fetch an image.
- Session images (ADR 0065) are private, bounded snapshots. Only completed
  message/tool operator content may carry image descriptors. Resolve Markdown
  images within the session project at the host. Authenticate every image GET
  and require a retained reference in the active target transcript. Generate
  thumbnails in a bounded worker (`uv sync --locked --extra images`); never
  automatically load public URLs or use an upload handle for downloads.
- An explicit operator upload (ADR 0053) is staged privately on the
  workstation by the authenticated HTTP listener. The Bridge validates the
  operator tier, attachment scope and host capability, and routes only the
  reference. The host resolves it for one native submit. A surface offers
  uploads only when the HTTP projection and the host both support them.
- Surfaces share `bridge/deskhelm_client`: one connection per process, the
  console resumed from its cursor on the same Bridge instance and reset on a
  new one, replayed interaction handed over once, commands never retried, and
  one copy of result wording in `deskhelm_client/texts.py`, which the web
  page receives with each snapshot. Surfaces decide approvals by Bridge
  approval id from the console, so a reconnecting surface still sees pending
  approvals, including one its transcript does not hold.
- The HTTP session view's `actions` says whether a session can take a prompt,
  steer, interrupt or configure now, and whether a prompt would queue. The
  workstation derives it from Bridge facts; Web and Android read it and never
  infer it from `activity` or capabilities. It grants nothing: the Bridge and
  host check every command (ADR 0055).
- Surfaces send while a turn runs: send queues the prompt, and send now joins
  the running turn where the session declares `steer`. Waiting prompts sit by
  the composer with send now and withdraw; a withdrawn prompt, or one that
  was not sent, goes back to the composer (ADR 0059).
- The web page (ADR 0036, ADR 0044) is a replaceable client: one process
  holds one operator connection and fans it out to browsers. A page opened
  later gets the Bridge's bounded recent window and pending approvals, which
  is not durable history. It never reads transcript files or focuses a
  browsed or newly created session. It serves on port 8766 and binds
  `127.0.0.1` unless `--allow-remote` is explicit.
- The web server folds each session's interaction events with
  `deskhelm_client.transcript`, which applies each event once by its
  sequence, and sends a browser a snapshot (again after a Bridge restart),
  then revisioned `sessions` and `patch` events; a page that misses a
  revision starts again from a snapshot. Keep transcript logic in that
  module, not in the page. The page is plain ES modules with no build step,
  framework, or dependency. Agent text is never parsed as HTML: it reaches
  the DOM as text, and only `http`, `https`, and `mailto` URLs become links.
  The page names its command ids, never retries a command, and labels an
  unknown outcome as unknown. A question card keeps a half-typed answer
  outside the DOM and redraws only when its state changes.
- Every web request needs the token stored with mode 0600 in the runtime
  directory. The printed `?token=` link sets an HttpOnly, SameSite=Strict
  cookie and redirects to a token-free path. A loopback bind accepts only
  `127.0.0.1` or `localhost` Host headers. POST requires `application/json`,
  and a browser Origin must match the request Host.

- Draw an agent's mark only with the page's `agentLogo` or Android's
  `OperatorUi.agentMark`, and build settings and form pages from
  `OperatorUi.group`, `openRow` and `switchRow`. Keep colour for states that
  need attention; idle takes none. Android vector paths need expanded arc flags.
- Every surface offers Chinese and English (ADR 0082). Add both languages with
  each new interface text and never decide anything by comparing displayed
  text. Python wraps Chinese text in `tr`, or `Later` when it is stored, with
  English in `deskhelm_protocol/english.py`; the page uses `t` and
  `assets/js/english.js`; the manager uses `desktop/internal/lang`; Android
  uses `values` for English and `values-zh` for Chinese. Clients name their
  language in each request. Run `tests.test_language`.

### Voice

- Keep `voice/` independent of the Bridge. The voice host
  (`bridge/deskhelm_voice_host`) is the composition boundary: it attaches at
  the voice tier, targets the focused session, and derives fixed notices from
  console transitions. Agent response content stays silent.
- Approval phrases (D3): an exact approval or rejection phrase decides the
  focused session's single answerable approval with a one-shot response and
  never becomes a prompt; with no such approval or several, it is refused
  with a fixed notice. Spoken `取消` discards the utterance and never rejects.
  Persistent, ambiguous, multi-question, and secret interactions stay in the
  vendor's own interface.
- The right-Alt listener is a child process that reads
  `/dev/input/deskhelm-ptt-kbd`, keyd's virtual keyboard, without `EVIOCGRAB`
  and holds a non-blocking flock on `ptt.lock` in the runtime directory; a
  second listener fails closed. Right Alt still reaches the compositor.
  DeskHelm does not inject keys or open the physical keyboard (ADR 0039).
- Model-backed voice stays opt-in. Validate the selected devices and model
  artifacts before attaching, and keep model imports lazy. PyTorch, CUDA,
  weights, and provider dependencies stay out of the root package: they are
  pinned in `voice/runtime/pyproject.toml` and its `uv.lock`, which install
  the checkout as an editable path dependency, and synchronize only into
  ignored or external storage.
- Allow one active PTT capture and transcription, bound speech queues, and
  require providers to honor cancellation. Starting PTT cancels only current
  interruptible playback. A PTT release must match its press's activation id
  and complete target.
- Gateway capture prefers `StreamingCaptureProvider`, validates format and
  continuity, and aggregates under fixed chunk, byte, and duration bounds
  until PTT release; batch providers stay compatible. Do not describe batch
  PTT capture as VAD integration.
- Preserve raw and normalized transcripts separately. Lifecycle and failure
  events carry no audio, transcript, prompt, or speech text.
- A new ASR request is the retry boundary: release provider locks on
  failure, never retry recognition implicitly, and check cancellation at each
  provider's documented inference boundary.
- Local audio follows the current PipeWire default source and sink unless a
  stable node name is configured. Re-resolve defaults from fresh inventory
  snapshots. A configured device that is missing fails with a message naming
  its setting, never its device, and never falls back silently. Do not
  persist numeric PipeWire object IDs or add Opus to this path. Discovery is
  read-only, and input and output diagnostics are explicit user actions that
  discard PCM after measuring it and play only short low-volume tones.
- Represent local audio as complete-frame S16LE PCM with an explicit rate and
  channel count. Keep `pw-cat` providers bounded by bytes and duration, own
  their process group, suppress private stderr, and terminate then kill
  within a bounded grace period. A validated command prefix such as
  `host-spawn -no-pty pw-cat` serves Distrobox; native execution uses
  `pw-cat`.
- Model streaming PCM as complete, contiguous chunks of at most 1 MiB with one
  immutable format and absolute frame positions. Each stream opens one VAD
  session with ordered alternating boundaries and an explicit flush. Live VAD
  stays optional, advisory, and disabled by default: it never stops or trims
  capture, skips final ASR, or publishes partial transcripts, and a failure
  emits one fixed event while PTT continues. The voice host does not enable
  it yet.
- Keep WebRTC, Silero, Paraformer/FunASR, SenseVoice/sherpa-onnx, Piper,
  Kokoro, and IndexTTS lazy, pinned with revisions, licenses, sizes, and
  checksums, and outside the root package. Silero resets state per stream,
  Paraformer uses one streaming cache per transcription, and shared models
  are serialized. SenseVoice is final-only and reports no first partial.
  Review FunASR Model License 1.1 and Piper's GPL-3.0-or-later runtime before
  packaging or distribution.
- Piper is the low-latency notification baseline and Kokoro the quality
  candidate; neither is the final production choice. A Kokoro directory uses
  `zf_xiaobei` for Chinese and `af_heart` for English. TTS first audio is the
  first complete provider chunk, not PCM-frame streaming, and cancellation
  during one model inference is not claimed.
- Keep the whisper.cpp fallback behind the DeskHelm ABI in
  `voice/native/whisper-cpp-shim/` with explicit library and model paths, and
  never fall back to it silently from another ASR provider.
- Keep benchmark corpora and observation formats versioned. Bound each NDJSON
  observation to 1 MiB, each result file to 64 MiB, each run to 10,000
  observations, and VAD samples to 100,000 chunks, 256 segments, and 64 MiB
  PCM. Record exact provider and model versions, licenses, and an anonymous
  system profile. External audio comes from versioned manifests with pinned
  revisions, HTTPS sources, SHA-256 checksums, licenses, and composition
  recipes, and stays in ignored storage.
- Live ASR and VAD diagnostics use versioned public phrases, keep PCM and
  recognized text only in memory, suppress provider output, and publish only
  signal, aggregate activity, accuracy, length, timing, and fixed failures.
  Input-level hints never change system gain, and diagnostic VAD never gates
  or alters ASR. Do not interpret a live ASR result until the user confirms
  whether they spoke the prompted phrase.
- Do not commit microphone captures, generated speech, model output, or local
  benchmark results without explicit provenance, consent, and redistribution
  terms.
- Once DeskHelm hardware audio exists, prefer its microphone unless the user
  selected another source; record disconnect fallback in an ADR first.
  ESP32-S3 plus Opus is a researched direction, not a selected MCU or frozen
  transport.

Record significant protocol, transport, concurrency, framework, MCU, or
licensing decisions in an ADR before implementation spreads across components.

## Build, Test, and Development Commands

The root package needs Python 3.11 or newer and has no runtime dependencies.
A repository-wide build system has not been selected; do not add a
placeholder task runner without an ADR.

Setup:

- `bash install.sh` installs the current source checkout for one Linux user.
  Render the release copy with `uv run --no-project python
  tools/release-installer.py TAG`; it reads the tagged template and embeds
  its source commit. Name packages with
  `tools/name-release-files.py`; both updaters look for the versioned names.
  See [the release procedure](docs/software/releases.md).
- `uv sync --extra ptt --locked`: synchronize the root environment with the
  optional `evdev` listener. Resynchronize after pulling so the editable
  install sees new packages.
- `cd voice/runtime && uv sync --locked --python 3.12`: synchronize the
  ignored, pinned voice runtime. Run it from that directory so uv resolves
  that project's lock.
- Link `tools/deskhelm-user-launcher` into the user's executable path. It
  preserves the invoking working directory by `exec`, uses the synchronized
  root environment without installing anything, and never injects a socket
  or signals a process. Only `codex --voice` and `voice` run under the
  checkout's encrypted `project-secrets` profile, which injects the
  `DESKHELM_ALPHA_*` voice settings without storing their values. Because
  `project-secrets` forwards output line by line, the Codex host's relay
  renders directly to the controlling terminal and redacts those values
  itself.

Run these from the Agent project directory; every Bridge command takes
`--socket` to name another Bridge:

- Bare `deskhelm` starts or reuses the default Bridge and one background
  Linux native discovery process before opening or reattaching the connection
  menu. Check both on each attachment. A different `--socket` uses only its
  own Bridge. `deskhelm --background` starts the default local services
  without the menu or network listeners. `deskhelm stop` stops only discovery.
  ADR 0052 defines read-only presence leases and capacity. The adapters
  probe vendor-owned sessions or verified foreground native Codex TUIs and project display names without
  submitting turns or changing vendor settings. Web and Android group these
  sessions under **仅发现**. Presence confirms existence only. Never imply
  the transcript is readable. Opening a row explains the available next steps
  and preserves the selected conversation and draft.
  Test with
  `tests.test_native_presence`, `tests.test_codex_discovery`,
  `tests.test_claude_discovery` and `tests.test_grok_discovery`.

- `deskhelm init` and interactive `deskhelm shell-init --install zsh|bash`
  offer optional login startup via the systemd user unit `deskhelm.service`.
  `--autostart` enables the local-only job immediately. `--no-autostart`
  disables future starts without stopping live processes. Keep noninteractive
  installation opt-in and bare `shell-init` suitable for eval. Preserve foreign
  units and use the stable installed launcher. Run `tests.test_startup` and
  `tests.test_serve_reopen` in isolated user directories.

- `deskhelm shell-init --install zsh|bash` enables interactive Codex and
  Claude in new shells. For Codex it supports
  `-m/--model`, explicit `--yolo` (or its long spelling) and startup
  `resume` in new shells (ADR 0054). Record tested Codex CLI versions as
  evidence. Route by the remote TUI interface and confirmed session, without
  a version allowlist. Preserve native argv on a pre-TUI fallback.
  `eval "$(deskhelm shell-init)"` enables it for one shell. Route through
  the local services, starting them unless `deskhelm stop` left `discovery.off`
  (ADR 0083). Let the native CLI resolve the resume
  picker, `--last` or an explicit target. Bind the confirmed thread in its
  original workspace. At startup, hand a selection from another project to
  native Codex before forwarding the resume. Pass initial prompts and unsupported
  arguments directly to the installed executable. Keep shell-routed terminals independent in
  the same directory, with one upstream TUI connection, vendor permissions,
  native thread history and selection-bound controls. Keep questions
  answerable even under `--yolo`. Proxy non-secret `item/tool/requestUserInput`
  on that connection only for shell launches. Keep answers separate from
  approval decisions and suppress a late second response. Test the shell
  boundary with `uv run --locked python -m unittest tests.test_codex_shell`.
- After installing shell integration, start `deskhelm`, enter `0`, and run `claude` or
  `claude --resume <UUID>` in the original project. The foreground route
  uses the local services on Linux and starts them on demand (ADR 0083). Leave unsupported
  or noninteractive arguments with the native CLI. Verify same-UUID
  terminal → operator → terminal continuity, single prompt delivery, zero turns
  during observation, and first-answer behavior for exercised permission paths.
  Claude Code 2.1.312 on Linux is field evidence. Test the host and shell
  boundaries with `uv run --locked python -m unittest
  tests.test_claude_live_host tests.test_claude_live_launch`.

- `deskhelm codex --check [--voice [--default-source]]`: check the installed
  CLI's remote terminal options in help mode. With `--voice`, also check the
  voice models, PipeWire selection, and right-Alt key without opening audio
  or loading weights.
- `deskhelm codex [--codex-sandbox workspace-write]`: run the managed Codex
  TUI here as one session. It needs no project secrets or voice runtime.
  `--tui` stays accepted, and `deskhelm alpha` is a hidden alias.
- `deskhelm codex --yolo`: launch that TUI with Codex's full-access,
  no-approval mode. This bypasses the sandbox and approval boundary; use it
  only when that level of access is intended.
- `deskhelm codex --voice [--default-source]`: also run the voice host for
  this session, with output in `codex-<digest>-voice.log`.
- `deskhelm agent claude` opens a native Claude TUI in an ordinary terminal
  without requiring shell integration. `deskhelm agent grok` runs the ACP host.
- `deskhelm agent claude resume <UUID>` resumes an exited native Claude
  session in its original project. Stop that host before running
  `claude --resume <UUID>` there. Check startup, writer exclusion and
  fallback with `uv run --locked python -m unittest tests.test_claude_resume`.
- `deskhelm` starts or reattaches to one connection service per Bridge.
  Authenticate both sides of the Linux control socket by UID. Only the newest
  terminal controls the menu. Closing or detaching with `0` keeps connections
  running, clears unused codes and discards pending confirmations. `q` stops
  only this service. Menu `8` pauses or resumes every remote listener at once,
  keeps pairings, gateway choices and loopback Web, and stays paused across
  restarts (ADR 0078). Menu `7` manages opt-in persistent roots. Recheck saved
  identities, invalidate stale launch catalogs on changes and keep outstanding
  receipts readable. Explicit launch flags override saved grants for one run.
  Grants apply to every enabled listener. Menu `3` enables, disables
  and pairs each saved gateway (ADR 0075). `--no-relay` skips the
  saved launchers entirely. Keep authentication, TLS identities and receipts
  separate. List one action per line in a single column. Use at most two
  digits for connection and pairing actions. Keep `q` for exit. Select
  devices from a snapshot and confirm before revocation. Overlay expired
  pairing codes in place and wait for an explicit refresh. `deskhelm` and
  `pair` remember a LAN choice per Bridge and only
  reuse it while offered by the current routes. Run `tests.test_serve`,
  `tests.test_serve_reopen` and `tests.test_native_launch` (ADR 0062).
- `desktop/` manages that same connection service without a terminal. It runs
  the hidden `deskhelm _manager` backend over JSON lines, which starts the
  service or forwards requests to its private socket. Keep every gateway,
  directory, device and pairing rule in `bridge/deskhelm_cli`, shared with the
  terminal menu; the GUI never reads terminal output and never takes the menu
  over. Keep this interface off every network listener and Web credential,
  and never log tokens or pairing codes. Closing hides the window only while
  a tray host exists and always ends a displayed pairing code. The session
  bus offers only window activation and the tray menu. Platforms without a backend say so
  and offer no action. Run `tests.test_serve_manage` with `tests.test_serve`
  and `tests.test_serve_reopen`, then `go vet ./...` and `go test ./...` in
  `desktop/`. Check the real window on a virtual display with isolated `HOME`
  and `XDG_*` directories (`desktop/README.md`, ADR 0077).
- On Windows (ADR 0079) the connection service offers loopback Web, LAN
  pairing, devices, pause and start/stop only. `deskhelm_cli.features` lists
  what the system lacks; the backend reports it as `unsupported` and the
  manager hides or explains it. Keep one request loop and one `Management`;
  the service is reached through `deskhelm_protocol.local`. The LAN leaf
  comes from `deskhelm-cert` (`desktop/cmd/deskhelm-cert`, `DESKHELM_CERT`)
  with the key on pipes only. State lives under `%LOCALAPPDATA%\DeskHelm`;
  still refuse symlinks and reparse points. Start child processes with
  `sys.executable -m`. The manager runs `python\python.exe` beside itself
  (`DESKHELM_PYTHON`), one instance per user, and owns login startup: only
  its own HKCU Run value, off by default, a foreign value preserved. Run
  `tests.test_serve_endpoint`, and cross-build and vet with `GOOS=windows`.
- `deskhelm web [--port 8766] [--allow-remote]`: serve the page. Open the
  printed `http://127.0.0.1:8766/?token=…` link once per browser.
- `deskhelm settings [--socket PATH]`: save the next Web port for this
  Bridge under XDG config. An explicit `deskhelm web --port` takes precedence.
  Optional Kitty tab bindings are documented in `bridge/README.md`.
- `deskhelm dashboard`, `deskhelm sessions`, and `deskhelm focus --agent-id
  <id> --session-id <id> --project-id <id>`: watch and steer, list sessions
  with pending approvals, or set the focus that voice speaks to.
- `deskhelm voice [--default-source] [--check]`: attach local voice to the
  running Bridge. Settings default to `DESKHELM_ALPHA_VOICE_SOURCE`,
  `DESKHELM_ALPHA_VOICE_SINK`, `DESKHELM_ALPHA_ASR_MODEL_DIRECTORY`, and
  `DESKHELM_ALPHA_TTS_DIRECTORY`; `--default-sink` also exists.
- `deskhelm simulate`: open a demo session that needs no agent.
- `deskhelm bridge`: run the Bridge in the foreground; hosts normally start
  it. A `--socket` must be absolute. It owns no Agent process and replaces
  the socket file that a SIGTERM leaves behind.
- `deskhelm audio status --list`, `deskhelm audio test-input --seconds 2`,
  and `deskhelm audio test-output`: resolve PipeWire devices without opening
  audio, or explicitly test the selected input or output.
- `<checkout>/.venv/bin/python -m deskhelm_host <claude|codex|grok>`, and
  `-m deskhelm_core`, `-m deskhelm_client`, `-m deskhelm_web`, or
  `-m deskhelm_dashboard`: the module entry points behind those commands.
- `uv run --project <checkout>/voice/runtime --locked --no-sync python -m
  deskhelm_voice_host [--check] [--no-ptt] [--default-source]`: the voice
  host behind `deskhelm voice`. Its right-Alt listener runs with the root
  environment's Python, which needs the `ptt` extra.

The LAN Android entry point is `deskhelm pair [--host <RFC1918 IPv4>]
[--port 8767] [--socket PATH]`. It needs OpenSSL. QR rendering uses libqrencode
when available or the optional Segno encoder (`uv sync --locked --extra
pairing`). Keep enrollment and device credentials scoped to the selected
Bridge and LAN host. The QR pins the leaf certificate before any HTTP
credential leaves Android. Verify code consumption, revoke active streams,
and keep browser login credentials separate (ADR 0049).

`deskhelm link --relay IPV4 --port ROUTE_PORT --ssh-port GATEWAY_PORT
--identity KEY --known-hosts FILE` serves the paired operator on loopback
and forwards it through the isolated gateway in `deploy/relay/`. Require a
verified SSH gateway key, the workstation's pinned TLS 1.3 leaf, and its
device credential. A gateway belongs to a project operator or a self-hoster;
each workstation key gets one port. Keep relay credentials, the system SSH
service and existing proxies separate. Run `tests.test_public_link` with
the root uv project and `sh android/tests/check-pairing.sh` with the Android
SDK and JDK (ADR 0050).

In the manager, a visible control always responds. When an action is not
possible yet, say why in plain words and offer the step that makes it
possible. Do not show a disabled control, except while an action runs.

The manager checks GitHub releases (ADR 0081). It shows what a new version
changes and downloads only after the user confirms and installs only a file that matches the release digest. Test an
update on Windows with the installer and `/S /UPDATE /SERVICE`.

Windows holds gateway tunnels with `deskhelm-tunnel` and imports them from a
pasted `deskhelm relay invite` text (ADR 0080). An invitation holds a private
key: never log, echo or commit one, and never pass it on a command line. Run
`tests.test_relay_invite` and `go test -race ./internal/tunnel` in `desktop/`.

`deskhelm relay setup USER@IPv4 [--name NAME]` 从工作站经已验证的管理 SSH
部署新的可信自建网关。只传公开配置，保留已有身份和服务。使用隔离的临时
HTTPS 端点检查转发、TLS 和 401。命名网关在 `deskhelm` 菜单
`3` 启用，也可用 `deskhelm relay --name NAME` 单独连接。运行 `tests.test_relay_setup` 和 `tests.test_public_link`；不要在日常
网关试装。官方服务隔离提案见 ADR 0067。

`deskhelm relay` executes the workstation's saved `deskhelm/relay/connect`
launcher under the user's XDG config directory (default `~/.config`) in the
current terminal. Bare `deskhelm` resolves that launcher's `link` options through a
private inherited Unix socket. Its own socket and launch options take
precedence. Deployment-specific endpoints and keys stay outside Git.

Android 会话通知（ADR 0076）默认关闭。`SessionWatch` 前台服务在后台持有同一条连接，`SessionAlerts`
判断提醒内容。锁屏只显示状态。通知上的批准须核对主机、epoch 和 `approval_id`，不重试，设备锁定时拒绝。
关闭时 App 退到后台仍断开连接。改动后运行安装版检查。

Android keeps an encrypted, bounded set of paired computers and one active
connection. Fence drafts, requests, callbacks and receipts by host and
connection generation. Migrate a single saved pairing before deleting the
old format. On `deskhelm web`, `pair` and `link`, `--launch-project ID=/absolute/directory`
grants one exact directory and `--launch-root ID=/absolute/directory`
also grants directory browsing and nested launches. Both are repeatable
and opt-in per listener. Accept only catalog IDs, recheck directory
identity without following symlinks, and keep paths out of Bridge frames.
The local Kitty host reports the actual ready Bridge key (ADRs 0051, 0061).
Do not send a prompt to initialize an empty session. Run
`uv run --locked python -m unittest tests.test_native_launch tests.test_settings`
and the Chrome and installed APK checks after launch changes.

Web/Android 在已授权目录新建 Codex 时默认提供权限选择，无额外启动参数。
默认只读、按需审批；已认证用户可以确认后新建 `--yolo` 进程。
服务端校验 `access` 并将其纳入回执冲突判断。不得记忆完全访问选择、
通过新建流程改变已有会话或自动回答审批（ADR 0069）。

已有 Codex 线程的权限切换独立于目录授权（ADR 0070）。只允许已认证 operator
在已验证、空闲、无待处理请求和排队的目标上单独发送 `configure_session.access`。
只映射内建策略；`thread/settings/update` 的空响应不确认权限，须等同一订阅的
`thread/settings/updated`。不得重试或改写全局设置。测试 `tests.test_codex_host`、
`tests.test_replay_transcripts`、`tests.test_web_surface` 以及两端安装验收。

Claude 仅对持有 UUID、支持原生预授权的受管 stream-json 进程开放权限切换（ADR 0071）。
默认启动保留 `default`，只有明确确认的新建请求可直接启动 `bypassPermissions`。
沿用 operator、空闲和二次确认限制；只按原生初始模式及匹配请求 ID 和目标模式的
`set_permission_mode` 回执确认切换。不得替前台接受警告或修改全局配置。
测试 `tests.test_claude_resume`、`tests.test_drivers`、回放及 Web 和 Android 仅权限会话。

The Android settings page contains Appearance and About. The app
checks GitHub's latest stable DeskHelm release on a 12-hour JobScheduler
interval and on foreground entry when due. A check, manual or automatic,
only asks. Show what a new version changes and download it after the user
accepts. Ask by itself once per version. Keep the automatic check toggle
and manual check under About. Use a separate public HTTPS connection. Only
install a bounded, digest-verified release APK for the same package and
signer with a higher version code. Respect Android installation consent,
preserve drafts and never uninstall to change signers. Run
`sh android/tests/check-pairing.sh` and verify in-place upgrades on a
disposable emulator after updater changes.

For each new Android version, update `android/app/src/main/assets/update-notes.txt`
and its English counterpart `update-notes.en.txt` (at most 100 characters a line).
Use the exact APK version name on line one, followed by 2–4 short, distinct
Chinese changes, one per line (at most 48 UTF-16 units each). The offer
of a new version instead lists the `- ` items under `## English` and
`## 简体中文` of the GitHub release, on Android and in the manager. Keep those
headings and write each change as one such line. Show unseen notes once
after upgrading. The installed list stays available offline under About.

Apply the persisted
system/light/dark choice to both the operator and scanner Activity resources;
system-following is the default. Keep the selected computer and drafts through
an Activity recreation.

Build the native Android operator from the repository root with
`android/gradlew -p android :app:assembleDebug` (SDK 35, JDK 17 or 21).
Use a USB-targeted `adb -d` for field checks when network devices are
also connected. Field-test LAN pairing over the phone's Wi-Fi. Keep manual
Web credentials and drafts in memory. Encrypt the paired credential with
Android Keystore. Unless session notifications are on, suspend the stream in the background and
resynchronize before enabling controls. See `android/README.md`.
For installed UI checks on a disposable emulator only, use `uv run --locked
--extra images --with playwright python tools/check-android-app.py --emulator
emulator-5554 --reset-app` (clears app data). See `docs/software/releases.md`.

Run tests from the repository root:

Most assertions read Chinese text. On a computer in another language, run the
suite with `DESKHELM_LANGUAGE=zh`.

- `uv run --project voice/runtime --locked --no-sync python -m unittest
  discover -s tests -v`: the full no-hardware suite. Model imports stay lazy.
  The root environment (`uv run --locked python -m unittest discover -s
  tests -v`) runs everything except the ASR provider tests, which need NumPy.
- `uv run --locked python -m unittest tests.test_core tests.test_core_server
  tests.test_host_link tests.test_drivers tests.test_codex_host
  tests.test_replay_transcripts tests.test_client tests.test_transcript
  tests.test_web_surface tests.test_dashboard_v2 tests.test_voice_host
  tests.test_cli_switch tests.test_simulate tests.test_user_launcher tests.test_settings -v`: the
  v2 core, hosts, drivers, transcript fold, surfaces, command line, and
  launcher without a vendor CLI, audio device, or model.
- `uv run --locked python -m unittest tests.test_codex_app_server_transport
  tests.test_codex_app_server_adapter tests.test_codex_app_server_fixtures
  tests.test_codex_tui_proxy -v`: the Codex WebSocket, thread attachment,
  approval proxy, and JSON-RPC fixtures without a model request.
- `uv run --locked python -m unittest tests.test_replay_transcripts -v`:
  replay every transcript in `tests/fixtures/replay/` through the real
  drivers.
- `uv run --no-project --with esprima python -I -c "import esprima, pathlib;
  [esprima.parseModule(p.read_text()) for p in
  pathlib.Path('bridge/deskhelm_web/assets/js').rglob('*.js')]"`:
  syntax-check every page module in a throwaway environment; there is no
  Node here. esprima knows ES2017, so write `catch (error)`, not `catch {`.
- `uv run --locked --with playwright python tools/check-web-page.py
  [--chrome /usr/bin/google-chrome] [--screenshots DIR]`: drive the page in
  Chrome against a real Bridge and scripted sessions, and check replies,
  tools, approvals, prompt outcomes, streaming, interrupt, focus, switching,
  and the theme. Playwright downloads no browser; run this after page work.
- `git diff --check`: detect whitespace errors.

Voice benchmark, corpus, and live diagnostic runners are documented with
their privacy limits in `voice/README.md` and `voice/benchmarks/README.md`.
Keep their observations, models, and native libraries outside Git.

Document component-specific commands in that component's `README.md`. Add a
repository-level wrapper only when multiple implemented stacks require it.

## Coding and Naming Conventions

Follow `.editorconfig`: UTF-8, LF line endings, a final newline, two-space
indentation, and no trailing whitespace. Makefiles use tabs. Prefer descriptive
names over abbreviations.

- Directories and files: `kebab-case`.
- ADRs: `docs/decisions/NNNN-short-title.md`.
- Dated research: `docs/research/YYYY-MM-DD-topic.md`.
- Protocol fields and configuration keys: `snake_case` unless an adopted
  ecosystem requires otherwise.
- Tests: name after observable behavior.

## Testing and Compatibility

DeskHelm has no users yet. Prefer the correct design over compatibility with
an earlier release: change the protocol when it is wrong, record the change
in an ADR, and expect every DeskHelm process to restart on upgrade
(ADR 0045). Do not add compatibility layers or version shims.

Add tests beside their component or under `tests/` for cross-component
behavior. Protocol and adapter changes require captured or synthetic fixtures,
including producing runtime versions where applicable. Test malformed input,
unknown events, cancellation, queue limits, and terminal states, not only happy
paths. Adapter changes keep the replay transcripts in `tests/fixtures/replay/`
passing and add a transcript for new vendor behavior. Recording a live vendor
session is an explicit operator action; recorded transcripts are anonymized
and reviewed before they are committed.

Firmware changes should include hardware-in-the-loop notes when necessary.
Record every untested hardware or model assumption explicitly.

## Git and Review

Use focused commits with short imperative subjects, optionally with a
conventional prefix, such as `protocol: define interaction envelope`. Do not
mix unrelated formatting, refactors, generated artifacts, or dependency updates
into a feature commit.

Before committing, run the relevant tests and `git diff --check`. Pull requests
should explain the problem, approach, validation, affected components, risks,
and linked ADRs. Include screenshots, recordings, schematics, or renders for
visible changes.

Do not commit secrets, credentials, generated binaries, model weights, vendor
archives, or files with unclear commercial licensing.
