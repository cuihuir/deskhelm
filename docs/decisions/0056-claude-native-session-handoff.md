# ADR 0056. Continue a Claude Code session by its native UUID

Claude Code owns the saved conversation. Its CLI documents that two processes
resuming one UUID can both write the transcript and lose messages on the next
resume. Its local inbox delivers peer messages under the recipient's inbound
messaging policy. A human submitting a prompt or answering a tool approval
needs the corresponding Claude operator interface.
[Claude session lifecycle](https://code.claude.com/docs/en/sessions) · [Peer inbox](https://code.claude.com/docs/en/cross-session-messaging#the-sessions-inbox-socket)

| User action | Writer | What DeskHelm does |
|---|---|---|
| Work in an ordinary `claude` terminal | Native TUI | Publish verified presence. The operator can copy the command for a later handoff. |
| Exit Claude and run `deskhelm agent claude resume UUID` in the original project | Claude's stream-json process | Ask Claude to resume that exact UUID. Open a fresh Bridge binding after native confirmation. |
| Start with `deskhelm agent claude` | Claude's stream-json process | Create a conversation. Report the native resume command locally once Claude confirms the ID. |
| Stop the host and run `claude --resume UUID` | Native TUI | Claude reads its own conversation. The closed host's Bridge key is retired. |

Check the vendor's active-session inventory before an explicit resume. A
matching live writer or an unavailable inventory leaves the target closed.
Serialize competing DeskHelm resumes locally by native UUID. The vendor's
ordinary CLI runs independently of this lock, so the user must finish the
current writer before opening the next one. A missing session or a different
UUID must never fall through to a new conversation. The invoking terminal
chooses the working directory. Claude 2.1.312 can resolve the same archive
from two directories whose names map to one Claude project key, such as
`work_dir` and `work-dir`. UUID confirmation therefore proves the
conversation's identity only. Run the command in the intended worktree.

The host verifies a resume on the stream for that process. A session-scoped
`SessionStart` command that does no work makes Claude report the startup
reason and UUID via `--include-hook-events`. The host requires both a
successful resume event for the requested UUID and the matching SDK
`initialize` response before publishing it. Fresh launches open normally
and learn the UUID from Claude's first `system/init` event. Initializing
the SDK and observing the operator must consume zero model turns. Record tested
CLI versions as evidence and evaluate the interfaces supplied by the installed
CLI. Preserve the existing fresh-session entry point when it can operate.
Use a new Bridge key for each managed launch. This fences delayed commands to
the launch that accepted them, including when the user revisits the same UUID.

Prompts stay on Claude's stdin and tool decisions answer the corresponding
native `can_use_tool` request once. The existing managed launcher selects
Claude's default permission mode, host approval prompts and strict MCP
configuration. One-off options from an earlier terminal invocation are
local to that invocation. Discovery publishes presence only. Copying a
handoff command on Web or Android leaves the native session, selected
conversation and draft intact.
[Native presence](0052-native-session-presence.md) · [Paired launch receipts](0051-native-operator-session-launch.md)
