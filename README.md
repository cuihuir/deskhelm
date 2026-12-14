<h1 align="center"><img src="bridge/deskhelm_web/assets/icon.svg" alt="" width="36" height="36" align="absmiddle">&nbsp; DeskHelm</h1>

<p align="center"><strong>Continue your Codex or Claude Code session from your phone.</strong><br>
Your agent runs in its native Linux terminal. Android and Web give you a second way in.</p>

<p align="center">
  <a href="#install-on-linux"><strong>Install on Linux</strong></a> &nbsp;·&nbsp;
  <a href="https://github.com/cuihuir/deskhelm/releases/latest/download/DeskHelm.apk"><strong>Download Android</strong></a> &nbsp;·&nbsp;
  <a href="#try-the-web-demo">Try the demo</a> &nbsp;·&nbsp;
  <a href="README.zh-CN.md">简体中文</a>
</p>

<p align="center">
  <picture>
    <source media="(max-width: 600px)" srcset="docs/images/readme-deskhelm-mobile.webp">
    <img src="docs/images/readme-deskhelm.webp" width="100%" alt="DeskHelm Web and the Android app showing the same Codex conversation and its format_duration Python function.">
  </picture><br>
  <sub>The same scripted conversation in the desktop browser and on an Android handset.</sub>
</p>

When your agent pauses to run a command, your phone shows what it wants to do.
Approve it once, read the result, then keep typing in the original terminal.
After you close the session, the vendor's own resume command brings back the conversation.
Opening a client, reading a diff, or reconnecting uses zero extra model turns.

## Install on Linux

```sh
curl -fsSL https://github.com/cuihuir/deskhelm/releases/latest/download/install.sh | bash
```

The installer sets up DeskHelm for your user in `~/.local/bin`. Install the signed
**DeskHelm.apk** on Android 8.0 or later. Switching from a differently signed test APK
requires fresh pairing codes. [Release downloads and checksums](https://github.com/cuihuir/deskhelm/releases/latest) · [Android installation guide](android/README.md#install-the-release)

### Start Codex in any terminal on Linux

With the vendor CLI installed, enable the shell integration once. Bash users can
substitute `bash` for `zsh`.

```sh
deskhelm shell-init --install zsh
```

Open a new terminal in your project and run these commands.

```sh
deskhelm
codex
```

`deskhelm` starts the local Bridge and session discovery, then returns to the shell.
You can now start `codex` or `claude` in other integrated terminals. Codex also supports
`codex -m MODEL` and native `codex resume` for supported sessions. [Codex terminal integration](docs/decisions/0054-codex-shell-launch.md)

### Continue a Claude Code session

You can also start Claude Code directly from an ordinary Linux terminal.

```sh
deskhelm agent claude
```

Leave that Claude terminal open and select the project on your phone. Both ends use the
same Claude process. Once it exits, use `claude --resume <UUID>` in the original project
to continue the saved conversation. [Claude terminal integration](docs/decisions/0057-claude-native-terminal-bridge.md)

## Connect your phone or browser

- **On the same Wi-Fi**, run `deskhelm pair` in another terminal and scan its one-time QR code with the Android app. Keep the pairing terminal open.
- **Away from home**, set up a self-hosted relay, then run `deskhelm relay` on the configured workstation and scan its QR code. This path requires Android 10 or later. [Relay setup](deploy/relay/README.md)
- **In a browser**, run `deskhelm web` and open the sign-in link it prints. For a local terminal overview, run `deskhelm dashboard`.

Pair each computer separately. Switching computers in Android opens that machine's
session list and restores its drafts. [Android operator guide](android/README.md#browse-sessions-and-switch-computers)

### Start a session from Android or Web

On a Linux desktop with Kitty and the desired Agent installed, start loopback
Web, LAN pairing and your configured public relay in one terminal.

```sh
deskhelm serve --launch-root work="$HOME/project"
```

Exit any standalone listeners first. Keep the Agent terminals running.
If prompted, choose the network shared with the phone. DeskHelm remembers
the address. Open the printed Web link or enter `2` for a LAN pairing QR or
`3` for a public pairing QR. Enter `1` for the overview and `q` to quit.

**Each grant applies to authenticated operators on all enabled listeners,
including the configured public relay.** Add `--no-relay` for local use.
Repeat `--launch-root` for multiple roots. Use `--launch-project` for one exact
directory. With no grants, launching is disabled. The standalone `web`,
`pair` and `link` commands still support separate grants.

Choose **新建会话** in the sidebar or Android header, browse from **work**,
confirm **使用当前目录** on Android, choose an Agent and press **创建会话**.
Send the first prompt after the session opens. [Launch scope and limits](docs/decisions/0061-operator-directory-browser.md)

## How a session travels

<p align="center">
  <img src="docs/images/session-travel.svg" width="720" alt="The native agent asks to run tests. DeskHelm forwards the request to Android and Web. Allow once travels back to the same agent, which runs the tests and sends the result to both screens.">
</p>

The session host translates the agent's tool request. The local Bridge tracks one
pending approval and delivers it to the operator. Answer at the keyboard and the
same request closes on the other screens. The terminal dashboard reads the Bridge
directly.

The Bridge keeps a short window of recent activity in memory. The vendor keeps
the durable conversation and handles native resume. [Architecture and session ownership](docs/architecture/native-session-control.md)

### Connecting from outside

The workstation opens an outbound SSH connection to the relay. Android checks the
workstation's TLS certificate against the fingerprint it received during pairing.
The relay can see connection timing and traffic volume. Conversation content stays
encrypted between the phone and the workstation. [Relay trust model](deploy/relay/README.md)

## Agent support

| Agent | What you can do from Android or Web |
| --- | --- |
| **Codex** · alpha | Send prompts, review diffs, and answer supported approvals and questions. When the session supports them, you can also attach files or photos and change the model or reasoning effort. |
| **Claude Code** | Send text, answer supported one-time permissions, and interrupt a running turn. While it is idle you can switch the model and reasoning effort; like `/model` and `/effort` in the terminal, Claude also keeps the choice for new sessions. Use the native terminal for slash commands, attachments and questions. |
| **Grok CLI** · experimental | Use the ACP adapter through `deskhelm agent grok`. Native same-session resume is still being verified. |

A message sent while an agent is working waits until the turn ends. With Codex
and Claude Code, choose **立即发送** (send now) to add it to the running turn
instead; Claude Code reads it after its next tool step. You can withdraw a
waiting message, and it returns to the composer. [How queued messages work](docs/decisions/0059-queued-prompts-and-send-now.md)

A terminal launched independently may appear under **仅查看的会话** (read-only sessions).
Remote input requires a supported live connection. [Verified workflows](docs/architecture/mobile-native-sessions.md) · [Explicit Claude handoff](docs/decisions/0056-claude-native-session-handoff.md)

## Try the Web demo

Run `deskhelm simulate` in one terminal and `deskhelm web` in another. Open the
browser link, select the demo session and send `approve`. You'll see a scripted
tool request you can approve and a result you can read. The demo needs no agent account.

## Why DeskHelm

In our Paseo trial, we couldn't reliably return from an imported conversation to
the same thread in the vendor CLI. In the herdr terminal view we tried, a long diff
and its approval prompt competed for space on the phone. We wanted native resume
at the desk and a touch-friendly approval wherever we were. [Product direction and trial notes](docs/product/README.md#为什么还需要-deskhelm)

## Designing extensions

The public plugin interface is in design. Examples include a Pi agent adapter,
a read-only approval inbox, an explicitly addressed group bot, and workstation
voice or hardware controls. [Extension design](docs/product/README.md) · [Current adapters](adapters/README.md) · [Protocol](protocol/deskhelm-v2.md)
