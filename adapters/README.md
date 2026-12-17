# Adapters

Runtime-specific drivers translate a vendor's process and wire format into
protocol v2 facts and effects. Each driver runs inside one session host
(`bridge/deskhelm_host`) and declares a capability matrix when its session
opens; the Bridge enforces that matrix and imports no adapter code.

| Directory | Runtime | Transport |
|---|---|---|
| [`codex/`](codex/) | Codex CLI | `codex app-server` over a local Unix WebSocket, with the managed TUI behind a proxy |
| [`claude/`](claude/) | Claude Code | Per-terminal mod on Linux, or `claude -p` stream-json with `--permission-prompt-tool stdio` |
| [`acp/`](acp/) | ACP agents | ACP JSON-RPC on stdio; Grok is the first flavor |

Vendor formats stay inside the adapter. Tool labels are fixed kinds, and
command lines, paths, tool arguments, thoughts, working directories, and
vendor error text stay out of content-free facts. Prompts reach the vendor
on stdin, never in process arguments.

When a turn fails, the Android and Web conversation shows the Agent's
display message as a plain-text system row before the failure status.
Claude Code's terminal reports it through `classic.StopFailure`. Its
stream-json route can repeat the same message in the assistant and result
frames. Codex uses `turn.error.message` and ACP uses the prompt RPC error
message. The host limits the first line to 512 characters and filters
locations and common credential formats. Only the operator interaction
stream receives this detail. The failure code still works without it.

A driver completes a streamed reply with its whole text and sends only new
tool output, or the whole output marked `replace` when the vendor replaced it
(Grok sends the whole content on each update). A tool's start fact carries
its command or path as content, for the operator only, and its complete fact
says whether it completed, failed, or was declined (ADR 0045). An exit code
comes only from the vendor. Claude and ACP report none, so their drivers call
a failed tool declined when they refused its permission request. An approval
request carries what it would allow, such as the command line or paths, as
its operator-only detail. Claude needs
`--permission-prompt-tool stdio`; without it, Claude Code 2.1.312 denies a
tool that needs permission without asking. The stream-json driver sends
the SDK `initialize` request at start because Claude sends `system/init`
only with the first prompt. Both Claude routes map `AskUserQuestion` to
a blocking input card. A complete answer goes back through the matching
permission hook or control request with the original tool input and a map
from exact question text to answers ([ADR 0063](../docs/decisions/0063-claude-operator-questions.md)). Grok
approvals use only the `allow_once` or `reject_once` option; without one, the
decision is undelivered and the request stays pending.

Compatibility evidence lives under `tests/fixtures/adapters/<adapter>/` with a
manifest that records source type, runtime version, and provenance. Replay
transcripts under `tests/fixtures/replay/<runtime>/` drive the real drivers;
every current transcript is synthetic.
