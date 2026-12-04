# DeskHelm

**Start in your terminal. Answer from your phone. Resume the same session.**

You start a task in Codex and leave your desk. When Codex asks to run a command,
you can read the command in the DeskHelm Android app and approve it once. If you
answer at the keyboard first, the request closes on your phone too. The next day,
run `codex resume` and choose that same thread, even with DeskHelm turned off.

DeskHelm connects coding agents on your Linux workstation to native Android and
the web. The vendor runs the tools, enforces permissions, and keeps the history.
DeskHelm shares recent activity and pending requests across your devices. Opening a
client, reading a diff, or reconnecting adds zero prompts or model turns.

[Install on Linux](#install-on-linux) · [Download Android](https://github.com/cuihuir/deskhelm/releases/latest/download/DeskHelm.apk) · [Try the Web demo](#try-the-web-demo) · [中文说明](docs/product/README.md)

## Why DeskHelm

We built DeskHelm because we wanted to move between a terminal and a phone several
times during one task. In our Paseo trial, importing a vendor session sometimes
failed. After working in Paseo, we couldn't reliably pick up the conversation
in the vendor CLI. In the herdr terminal view we tried, reading a long diff on a
phone meant scrolling a terminal pane to find the approval prompt. Ovis, a client
for herdr, now offers mobile chat and tappable approvals. Our test follows the work
one step further, back into the original vendor thread after DeskHelm exits.
[Paseo session import](https://github.com/getpaseo/paseo/blob/476ad7f414a81f8832ca0d93b87b7c85fca8baab/packages/server/src/server/agent/import-sessions.ts) · [Ovis agent support](https://github.com/devswha/ovis/blob/3d6166fe48c6b9dabb40ac70f389779891796e79/docs/guide.md#supported-agents)

## Try the Web demo

After installing DeskHelm, start a scripted session. It works without an agent
account.

```sh
deskhelm simulate
```

In a second terminal, run `deskhelm web`. Open the local sign-in link it
prints, select the demo session, and send `approve`. Review the simulated
command and approve it to see the result.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/web-page-dark.png">
  <img alt="DeskHelm Web showing a Claude Code file diff and the command awaiting approval alongside the session list" src="docs/images/web-page-light.png">
</picture>

## Use your own session

### Install on Linux

The **v0.4.0** release includes a per-user Linux installer and a signed Android
APK. Run this on your Linux workstation.

```sh
curl -fsSL https://github.com/cuihuir/deskhelm/releases/latest/download/install.sh | bash
```

The installer uses uv to set up the locked Python environment and puts
`deskhelm` in `~/.local/bin`. Add that directory to `PATH` if needed. To install
from a source checkout, run `bash install.sh` from its root.
[Release and source downloads](https://github.com/cuihuir/deskhelm/releases/latest)

On Android, install **DeskHelm.apk** from the same release. The app supports
Android 8.0 and later, and public relay connections require Android 10 or
later. If you already use a debug APK, check the signing-key and pairing
instructions before switching. [Android installation and pairing](android/README.md#install-the-release)

### Start Codex in any terminal on Linux

With Codex CLI installed, enable the integration once for your shell. Use
`bash` in place of `zsh` for Bash.

```sh
deskhelm shell-init --install zsh
```

Open a new terminal in your project directory and start DeskHelm and Codex.

```sh
deskhelm
codex
```

The first command starts or reuses the local Bridge and session discovery, then
returns you to the shell. In other enabled terminals, start Codex as usual. You
can select a model with `codex -m MODEL` or pick up work with `codex resume` in
the thread's original project. Enabling shell integration adds a line to your
shell startup file and leaves the agent's own configuration intact. [Supported launches and native fallback](docs/decisions/0054-codex-shell-launch.md)

Keep the agent running and use a second terminal for the client you want.

| Where you are | What to do |
|---|---|
| Android on the same Wi-Fi | Run `deskhelm pair`, scan the one-time QR code in the app, and keep the pairing terminal open. |
| Android away from home | Set up a self-hosted relay, then start the workstation link and scan its QR code. Keep the link running. [Relay setup](deploy/relay/README.md) |
| At your desk | Run `deskhelm web` and open the local link, or run `deskhelm dashboard` for the TUI. The dashboard and `deskhelm settings` can also open with [terminal shortcuts](bridge/README.md#terminal-settings-and-shortcuts). |

### Continue a Claude Code session

In an ordinary Linux terminal, run `deskhelm agent claude` in your project.
It starts the Bridge if needed and opens the native Claude Code interface in
that terminal. Select the project on your paired phone and leave this terminal
open. Both devices use the same running Claude process.

Enable shell integration once with `deskhelm shell-init --install zsh` or
`deskhelm shell-init --install bash`. Open a new terminal in your project
directory, then run `deskhelm` and start `claude` as usual. For closed, saved
conversations, use `claude --resume <UUID>` in the original project directory.
Leave Claude running and select that session in the paired Android app or in
the local console started with `deskhelm web`. To connect over the internet
with an existing public pairing, run `deskhelm relay` on the configured
workstation. [Foreground Claude integration](docs/decisions/0057-claude-native-terminal-bridge.md) · [Relay setup](deploy/relay/README.md)

Send text from Web or Android when Claude is idle, then continue typing in the
same terminal. Use Claude's terminal controls for slash commands, model
selection, questions, attachments, and interrupting a turn. Answer supported
permission requests once at the keyboard or from an operator. Keep one
Claude process writing a conversation at a time. Exit it before resuming the
same UUID elsewhere. DeskHelm pauses remote prompts and approvals when it
verifies another live writer for that conversation.

With Claude Code 2.1.312 on Linux, Android continued the same conversation
through a public relay using the live provider. Separate tests with an
isolated Messages fixture verified one-time Bash approval from Android and
competing terminal and Web decisions. [Acceptance record](docs/decisions/0057-claude-native-terminal-bridge.md)

When an independently running terminal appears under **仅查看的会话**, you
can copy its handoff command while the session is listed. Finish the current
turn, exit Claude, then run the copied command in the original project directory.

```sh
deskhelm agent claude resume <UUID>
```

To return a handed-off conversation to the terminal, stop the host and use
`claude --resume <UUID>` in the same directory. [Manual Claude handoff](docs/decisions/0056-claude-native-session-handoff.md)

## Agent support

Codex and Claude Code are the first-party targets. These capabilities describe
**v0.4.0**. A verified independent terminal appears in the
collapsed **仅查看的会话** list. Its row tells you the agent is online. Remote
input requires a live session opened through a supported path.

| Agent | Discover an independent session | Start a session you can control from Web or Android | Resume the same thread in the vendor CLI |
|---|---|---|---|
| Codex (alpha) | Yes, for recognized foreground terminals | Bash/Zsh shell integration or `deskhelm codex` | Verified on supported launches using the original Codex thread ID |
| Claude Code | Yes, for vendor-listed interactive terminals | Bash/Zsh shell integration or explicit `deskhelm agent claude` | `claude --resume <UUID>` after the current writer exits |
| Grok CLI (experimental ACP adapter) | Yes, when discovery can verify it | `deskhelm agent grok` | Same-thread round trip awaits verification |

In one field test, Android sent a prompt and approved a command over the public
relay, then native Codex resumed the same thread ID. The Bash/Zsh round trip
was verified with **Codex CLI 0.173.0**. Every build goes through the same
remote terminal and session checks. On 0.151.0, testing covered remote options
and the app-server handshake only. [Field records](docs/architecture/mobile-native-sessions.md) · [Shell integration](docs/decisions/0054-codex-shell-launch.md)

## How a session travels

```mermaid
flowchart TD
  agent["Vendor CLI and native history"] <--> host["Session host and adapter"]
  host <--> bridge["Local Bridge"]
  bridge <--> tui["Terminal dashboard"]
  bridge <--> view["Shared session view"]
  view <--> web["Desktop Web"]
  view <--> phone["Native Android"]
```

Each session host translates events and user actions through the agent's own
interface. The Bridge tracks the live session, pending requests and delivery
receipts, and keeps a bounded window of recent activity in memory. If the Bridge
restarts, a surviving host reconnects and reports outstanding requests. Earlier
activity in that window is lost. The vendor retains the history used for native
resume. The proposed adapter interface would also let clients request older
entries read-only from a supported vendor history source. [Core architecture](docs/architecture/native-session-control.md)

Web and Android render the same replies, diffs and requests with controls suited
to each screen. You can read Markdown, expand code, send a file or photo, and
choose a model and reasoning effort where the session supports it. Each device
keeps its own draft and reading position. [Android operator guide](android/README.md#browse-sessions-and-switch-computers)

### Connecting from outside

The workstation opens an outbound SSH connection to your configured relay.
The Android app uses the certificate fingerprint from pairing
to authenticate the workstation. TLS runs from phone to workstation. The VPS
forwards encrypted traffic and can see network addresses, timing and traffic
volume. The workstation authorizes and revokes phones. [Relay setup and trust model](deploy/relay/README.md)

Scan a separate QR code for each computer. Switching computers in the app shows
that workstation's sessions after synchronization. Drafts and pending actions
stay with the computer and session where they began.

## Designing extensions

The public plugin interface is **in design**. A plugin will declare the events
it needs, the content it can show, and the actions a user can take. Web and
Android will render the same declaration with their own controls. An author
building a status list should be able to start with a manifest and a sample
event, without writing client code or running a model.

| Proposed example | What the extension contributes |
|---|---|
| **Pi agent adapter** | The reference for community authors bringing dsh, zcode or Grok CLI to the plugin interface. It exposes native capabilities and must demonstrate a terminal → phone → native CLI round trip on the same session. |
| **Waiting on me** | A standalone read-only list of sessions waiting for a decision. It subscribes to request status on a selected workstation. Tapping a row opens the original request. Answering in the terminal clears the row. |
| **Group chat bot** | A user addresses a participant and assigns a bounded task. The group shows the assignment, result and cancellation. Each assignment is delivered once. Replaying the group starts zero new tasks. |
| **Workstation voice and physical controls** | Voice input, Bluetooth remotes and gamepads connect to the workstation. A device can display session status and act on the explicitly focused session. A focus change during a press or utterance cancels the pending action. |

A reminder needs only a session and request reference. Reading the underlying
command, sending information to an external service, and acting on a request
each require their own permission. A review extension could put a comment on a
specific version and line of a diff into the user's draft. The user chooses
when to send it back to the agent. A review bot may receive read-only access
to that project. The workstation keeps its assignment and result with references
to the original diffs and attachments.

[Current adapters](adapters/README.md) · [Bridge and local voice](bridge/README.md) · [Protocol v2](protocol/deskhelm-v2.md) · [Design decisions](docs/decisions/)
