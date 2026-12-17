# ADR 0054. Join the native Codex terminal at launch

The user wants to start DeskHelm once, then type `codex` in an ordinary
terminal and continue that conversation from an operator. Herdr can identify
agents from the processes and screens in terminal panes it hosts. DeskHelm
uses Codex's structured interface so operators receive messages and approvals
addressed to their session.

Codex 0.173.0 offers no subscribe-only method. Rejoining a live native thread
with `thread/resume` updates the app client associated with it and can wake
queued work on an idle thread. The same request can load an unloaded thread.
Discovering an arbitrary terminal therefore continues to grant presence only.

Offer an opt-in Bash/Zsh function for interactive `codex`, model selection
(`-m` or `--model`), explicit `--yolo` (also spelled
`--dangerously-bypass-approvals-and-sandbox`), and startup `resume`.
The function checks candidate arguments through stdin to keep an initial
prompt out of DeskHelm process arguments. Only supported interactive launches
use the running local service. Shell scripts, other arguments, vendor binaries
called directly, and existing aliases and functions retain their native entry
points. Enabling the function changes no Codex configuration or executable.

Each routed launch owns a private Codex app-server and runs the native TUI
on its original JSON-RPC connection through a local proxy. Bind to the TUI's
confirmed selection and forward operator commands on that channel. Keep native
permissions and configuration, fence commands to one selection, and use the
original approval request on its original connection. Each terminal gets an
independent socket, including two terminals in the same directory. Closing
the terminal releases its host. The vendor owns the thread and native resume.

Record tested versions as field evidence. Ask the installed CLI to parse
the remote TUI options in help mode, then use the actual private app-server
and verify the TUI selection. For shell launches, an unavailable remote
interface before TUI startup hands the original arguments back to Codex.
Once the TUI starts, preserve its exit and never replay the launch on error.
Let the vendor resolve the startup picker,
explicit thread ID or name, and `--last`. A model override goes to the native
TUI. Its startup picker can still hold its connection when the conversation
connects. During startup resume only, let the incoming connection claim the
primary channel once the picker releases it, within the connection timeout.
Users can also resume from the integrated TUI via `/resume`. Pass the project
directory explicitly at TUI launch so Codex shows its native trust prompt and
can honor `tui.resume_cwd = "current"`. On a TUI resume or fork, check the
saved workspace using a metadata-only read on the original channel before
letting Codex act. If the initial resume selection belongs to a different
workspace, close the host and run native `codex resume` with that exact UUID
and any requested model. This preserves Codex's saved/current workspace
preference. The private app-server receives no resume or turn for this handoff.
Selections require a writable user root in the launch directory.
The explicit full-access launch checks Codex's effective sandbox and approval
policy before granting operator controls. Other CLI argument combinations
still participate in terminal presence discovery (ADR 0052).
Read-only history, cached subagent panes and secret questions stay in the
native UI. Web and Android can answer non-secret questions (ADR 0046).
Route synchronous replies through the original TUI request, with one winner
between the keyboard and the operator. Keyboard and operator submissions can
contain identical text; correlate operator echoes by the vendor's client
message ID. Unsupported selection or a lost connection must fence pending
operator writes while allowing the native terminal to continue.

[Herdr agent detection](https://github.com/herdrdev/herdr/blob/e8d7d9705a7a2c89cef4dd42079379f05685af87/docs/preview/website/src/content/docs/agents.mdx)
· [Codex 0.173.0 running-thread resume](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/app-server/src/request_processors/thread_processor.rs#L5007)
· [Codex idle lifecycle](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/app-server/src/request_processors/thread_lifecycle.rs#L1405)
