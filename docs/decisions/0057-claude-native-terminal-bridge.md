# ADR 0057. Connect the foreground Claude Code terminal at launch

Status: Accepted. ADR 0058 moves model, effort and interrupt to the operator;
ADR 0060 keeps approvals open while the dialog waits and shows visible
thinking text. ADR 0065 adds image viewing and this revision adds uploads.

The operator should be able to continue work while the original Claude Code
terminal remains open. Claude Code owns its conversation, permissions, and
native resume. ADR 0056 remains available for deliberate handoff between
processes. Ordinary, independently launched terminals remain discoverable
under ADR 0052.
[Session lifecycle](https://code.claude.com/docs/en/sessions) ·
[Native UUID handoff](0056-claude-native-session-handoff.md) ·
[Native presence](0052-native-session-presence.md)

Extend the opt-in interactive Bash/Zsh integration on Linux. With DeskHelm
already running, supported invocations such as `claude` and
`claude --resume <UUID>` launch the native TUI with a session-scoped Claude
Code mod and a local DeskHelm host. Claude owns the foreground terminal and
receives the original launch arguments. A disabled or unsupported integration
leaves the normal Claude command available, with read-only discovery for
verified unbound sessions.
Load the mod for the invocation only. Preserve the user's settings and other
plugins. Each launch has its own private Unix socket and host, including two
terminals in the same directory. Bind the socket to the launching process and
authenticate mod requests before opening a writable Bridge lease.
[Claude Code mods](https://code.claude.com/docs/en/plugins/mods/overview) ·
[Codex shell integration](0054-codex-shell-launch.md)

Bare `deskhelm agent claude` in an interactive foreground Linux terminal opens
this same native TUI and starts the Bridge if needed. The explicit UUID handoff,
noninteractive invocations and operator-managed launches keep their stream-json
entry point. Two Claude processes that open one saved UUID can write separate
branches to its file while displaying their own live conversations. Keep one
writer for the complete terminal and operator interaction.

When an integrated launch explicitly names a UUID already reserved by DeskHelm,
report the conflict before invoking the vendor. Before forwarding a prompt or
approval, the host checks the vendor inventory for another live Claude process
holding that UUID. A verified collision pauses remote decisions and prompts
for the affected binding. The operator sees how to recover, and the terminals
remain under user control. An unavailable inventory cannot prove a collision.
The checks use no model turns or transcript writes.

Start observing on the vendor's interactive `session.start` event. Read the
native UUID from `$.session.id()` and retire it on `session.end`. Claude Code
2.1.312 emits `session.end` on `/clear`, and reading the current ID identifies
the new conversation. Allocate an opaque Bridge key for each selection,
including a return to the same UUID. A Bridge restart can reuse the current
host selection. A stale request remains tied to the key it named. Starting the
host, observing it, attaching a surface, and reconnecting must cause zero extra
model turns.

Send idle-session text once using the mod's native
`$.prompt.submit({ text, asUser: true })` call. Correlate the result with the
Bridge command and suppress the corresponding vendor echo by its origin.
Preserve keyboard input through the same native conversation. Use vendor events
for reply and tool attribution. Use the terminal for slash commands.
[ADR 0063](0063-claude-operator-questions.md) adds operator
answers to supported questions. [ADR 0058](0058-claude-operator-settings-and-interrupt.md)
replaced the original rule that also kept model configuration and interrupt
there. Keep event data and pending requests bounded. Vendor history and local
configuration remain with Claude Code.
[Mod API](https://code.claude.com/docs/en/plugins/mods/api) ·
[One message per prompt](0042-one-user-message-per-prompt.md)

Use [operator attachment staging](0053-operator-prompt-attachments.md) for
one file per prompt. Claude Code 2.1.312 accepts only text for mod submits
and appended user rows. In an isolated foreground test against a scripted
local Messages service, quoted `@` references to an image and a document
did not expand in a mod submission, even inside the project. A scripted
`Read` did deliver the uploaded PNG as an image block to the next request.
Pass a JSON-quoted `Attached file:` path through the existing native text
submission or steer. This does not guarantee that Claude reads the file;
Claude still decides whether to read it, under its own permissions. Never
submit an extra prompt. Publish the original text and filename, not the
staged path in the native echo. Include a separate snapshot for images.
For a `Read` of an exact attachment sent on this selection, identify the
upload by name. Other approvals involving staging paths stay in the native
terminal rather than showing a redacted command for approval.

The mod forwards main-loop composer and successful tool result image blocks
when present. Only the authenticated per-launch `/image` exchange accepts
up to 12 MiB of JSON (8 MiB decoded), with two concurrent requests. Other
requests keep their 512 KiB limit. Consume at most eight pending image
references once within the same selection. If a preview fails, the original
prompt or tool result remains usable. Neither the bytes nor a local path
serves as a Bridge image reference.

Publish a running turn as Claude Code stores it. In Claude Code 2.1.312,
`session.append` reports each completed response block from the model, a
text block or a tool use, as its own row, and each tool result through the
`tool-result` door. Publish each main-loop text block as an assistant
message and each tool use and result as a tool, with the command or path as
content. Skip thinking, subagent rows and engine stand-ins such as an API
error, which carry no request role. The `turn.complete` answer repeats the
last text block, so publish it only when that block did not arrive. Claude
reports a terminal refusal and a failed tool alike as an error result, so
only a refusal that DeskHelm delivered is declined. `MessageDisplay` line
deltas name turn and message ids that match neither `turn.start` nor the
stored row, so a long text block appears when it completes. Display events
yield to the events that keep the binding when the private link backs up.

Use the native `PermissionRequest` decision path when the installed CLI supports
sharing a request with its original terminal dialog. Offer one-time allow and
deny for a matching supported tool request from the current main turn. Claude
arbitrates the terminal and operator answers. Cancel the corresponding operator
card when the dialog resolves or the selection closes. Leave ambiguous,
unsupported, and expired requests to the native terminal.
[PermissionRequest](https://code.claude.com/docs/en/hooks#permissionrequest)

In a disposable Claude Code 2.1.312 session, the original Bash dialog stayed
interactive while `classic.PermissionRequest` awaited a remote choice. A
terminal allow ran Bash once before a late hook deny returned. In a separate
request, a hook allow resolved the native dialog without a keyboard answer and
ran Bash once. The classic hook could continue after the terminal answered, so
observe the native tool or turn result to retire the card. A hook response by
itself establishes only that DeskHelm handed the decision to Claude. Keep the
wait within the vendor's hook budget and let Claude handle unresolved requests.

Field acceptance used ordinary interactive Zsh, installed Claude Code 2.1.312,
the real Bridge and authenticated Web UI in Chrome, and an isolated Messages
fixture. Keyboard → browser → keyboard shared one foreground process and one
Claude UUID. The browser prompt reached Messages exactly once, and opening or
reloading Web made zero additional requests. A second same-directory terminal
kept its own conversation. Web approval and terminal approval each ran their
Bash command once. After a terminal decision, Web refused the stale ticket.
Restarting only the Bridge preserved both live keys and allowed continued
submission on the same native UUID without a model request during reconnect.
`/clear` kept the foreground process and fenced the old Bridge key. An explicit
`claude --resume` recovered the original native UUID under a fresh Bridge key.
While the native `/resume` picker was open, a Web submission to the old key
was reported undelivered and generated zero additional model requests.

A separate live test used Claude Code 2.1.312 on Linux and an already paired
Xiaomi Android phone connected through the public VPS relay. The phone sent one
prompt, and random markers verified context in both directions between Android
and the original foreground Zsh terminal. The native process and UUID stayed
the same. Native `claude --resume` reopened that UUID and the phone and keyboard
repeated the exchange with fresh markers. The account reported model
`claude/claude-opus-5-5`. Both runs used the public relay without ADB reverse.

A separate approval check used the same installed Android app and public
pairing with an isolated Messages fixture. The phone showed the exact Bash
command from the native dialog. Approving once added one line to the test
file. The terminal and phone both displayed the reply, and the pending card
closed. Leaving the phone on the idle session made zero model requests.

The explicit foreground entry also passed keyboard → Chrome → keyboard with a
cold Bridge, shell integration disabled and an isolated Messages fixture.
After a raw native `claude --resume` opened a second process for the same UUID,
the next Web message was undelivered and the fixture received no additional
request. A separate stream-json host reproduced the collision and stopped
remote submissions. On the paired Xiaomi, reopening an affected conversation
with one foreground process restored visibility of both user prompts and
assistant replies across three alternating terminal and phone turns.

An isolated Claude Code 2.1.312 TUI with a scripted Messages fixture
recorded these rows for Bash, Read, parallel and failed reads, a terminal
refusal, thinking, an API error and an interrupted reply. Through
`deskhelm agent claude` and a private Bridge, an operator client then saw
each reply block and each tool start, output and result in order, and the
final answer once. A remote approval ran its command once, and a remote
rejection was declined. Neither thinking nor the API error text appeared,
and an interrupted reply kept its partial text. On the paired Xiaomi
through the public relay, a fixture turn showed two reply blocks and
completed Read and Bash tools while the session was still working.
Observation added no model requests.
