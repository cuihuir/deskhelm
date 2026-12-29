<h1 align="center"><img src="bridge/deskhelm_web/assets/icon.svg" alt="" width="36" height="36" align="absmiddle">&nbsp; DeskHelm</h1>

<p align="center"><strong>One place to follow coding agents and act on their requests.</strong><br>
Start in your native terminal. Continue the same session on Android or the Web.</p>

<p align="center">
  <a href="#install-on-linux"><strong>Install on Linux</strong></a> &nbsp;·&nbsp;
  <a href="https://github.com/cuihuir/deskhelm/releases/latest/download/DeskHelm.apk"><strong>Download Android</strong></a> &nbsp;·&nbsp;
  <a href="#connect-your-phone-or-browser"><strong>Connect</strong></a> &nbsp;·&nbsp;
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

## What is DeskHelm?

DeskHelm is a cross-platform control center for coding agents. It connects to the tools you already use, rather than replacing them with another chat client or streaming your desktop.

- **Find work.** See which sessions are running, which need a decision, and which are discoverable but not connected.
- **Act from another device.** Review a command or diff, answer a question, or send the next prompt. Return to the same session at your keyboard.
- **Keep control.** Your agent runs on your computer. The vendor owns the conversation history and native resume. Looking at a session or reconnecting never starts a model turn.

**Available today:** Linux terminals, the Codex desktop app on Windows (preview), native Android and desktop Web. Connect over Wi-Fi or use a [self-hosted relay](deploy/relay/README.md). [Agent support](#agent-support) · [How it works](#how-a-session-travels)

**Planned, not shipped:** Claude Desktop Code and DeepSeek Harness sessions, and an invitation-only relay. Each integration needs independent verification. [Product direction](docs/product/README.md)

## Install on Linux

```sh
curl -fsSL https://github.com/cuihuir/deskhelm/releases/latest/download/install.sh | bash
```

The installer places the launcher in `~/.local/bin`. To install from a checkout, run `bash install.sh` instead. On Android 8.0 or later, install the signed [DeskHelm.apk](https://github.com/cuihuir/deskhelm/releases/latest/download/DeskHelm.apk). [Checksums](https://github.com/cuihuir/deskhelm/releases/latest) · [Android installation guide](android/README.md#install-the-release)

**Run `deskhelm`** to start any missing local services and [open the connection menu](#connect-your-phone-or-browser).
Enter `2` for the Wi-Fi QR code or `0` to hide the menu and keep the services running.

### Windows preview

Needs 64-bit Windows 10 or later and the Codex desktop app (ChatGPT). Phones on the same local network connect directly. Connections from elsewhere need a [self-hosted gateway](deploy/relay/README.md).

1. Download and run [DeskHelm-Setup.exe](https://github.com/cuihuir/deskhelm/releases/latest/download/DeskHelm-Setup.exe). It is not code signed, so Windows may warn about an unknown publisher. Check the SHA-256 on the release page first.
2. Open DeskHelm, start the connection service and allow local connections. Windows asks for administrator consent once.
3. Choose **接入 Codex** (link Codex), quit Codex completely, open it again and open a conversation.
4. Pair the phone on the **连接** (connections) page.
5. For connections from elsewhere, run `deskhelm relay invite USER@IP --port 28769` on a Linux computer that manages the gateway, paste the invitation on the **连接** page, and pair the phone through that gateway. An invitation works like a password. Keep it private.

The computer and the phone can use the same conversation at once. Linking only sets your user's `CODEX_CLI_PATH`, and the settings page turns it off. A Codex update may break the link. If it does, turn it off and Codex starts as it did before.

### Linux desktop manager (optional)

The window is the same code as on Windows, with light and dark styles. Its text is in Chinese. Install DeskHelm with the command above, then download [DeskHelm-linux-x86_64.tar.gz](https://github.com/cuihuir/deskhelm/releases/latest/download/DeskHelm-linux-x86_64.tar.gz):

```sh
tar -xzf DeskHelm-linux-x86_64.tar.gz
DeskHelm/deskhelm-desktop --install
```

Open DeskHelm from the application menu. Repeat these steps to upgrade.

### Try the Web demo

Run `deskhelm simulate` in one terminal and `deskhelm` in another. Open the
Web link from the overview, select the demo session and send `approve`. You'll see a scripted
tool request you can approve and a result you can read. The demo needs no agent account.

### Optional startup at login

Run `deskhelm init` at any time. Enter a number and press Enter.

| Choice | Effect |
| --- | --- |
| `1` | Enable the systemd user service and start the local Bridge and session discovery now and at login. |
| `2` | Disable future login startup. Running services and agents stay up. |
| `0` or Enter | Keep the current setting. Startup is off on a fresh install. |

Login startup opens no terminal or network listeners. Run `deskhelm` for Web, LAN
and the configured relay. Manual startup works without systemd. To start just the
local services, run `deskhelm --background`.

### Start Codex in any terminal on Linux

With the vendor CLI installed, enable the shell integration once. Bash users can
substitute `bash` for `zsh`.

```sh
deskhelm shell-init --install zsh
```

Interactive shell installation also offers the login startup choice. Open a new
terminal in your project, run `deskhelm`, and enter `0` to hide the menu. Then run

```sh
codex
```

While local services are running you can start `codex` or `claude` in any integrated terminal. Codex also supports
`codex -m MODEL` and native `codex resume` for supported sessions. [Codex terminal integration](docs/decisions/0054-codex-shell-launch.md)

### Continue a Claude Code session

Start a new managed terminal before using `/fork` or `/bg`.
A verified background session appears separately and supports text even after
its original terminal exits. Use Claude’s Agent View for permissions and other
controls. Existing unbound sessions are discovery-only. DeskHelm does not
import earlier vendor history.

You can also start Claude Code directly from an ordinary Linux terminal.

```sh
deskhelm agent claude
```

Leave that Claude terminal open and select the project on your phone. Both ends use the
same Claude process. Once it exits, use `claude --resume <UUID>` in the original project
to continue the saved conversation. [Claude terminal integration](docs/decisions/0057-claude-native-terminal-bridge.md)

## Connect your phone or browser

**Run the same command on Linux to start DeskHelm, find the menu again or get a new QR code.**

```sh
deskhelm
```

Use a separate terminal if your agent is running. Each invocation checks the
Bridge and session discovery, starting either if missing. Look for
**连接管理** (connection menu). If asked, choose the computer's address on the
phone's network by number. DeskHelm remembers it. Running the command again
moves the menu to this terminal and keeps the same services and ports. No tmux setup is needed.

| What you want to do | Enter a number, then press Enter |
| --- | --- |
| Open Web on this computer | `1` returns to the overview. Open the full sign-in link in the computer's browser. |
| Pair Android on the same Wi-Fi | `2` shows the LAN QR code. Tap **扫描配对二维码** in the Android app. |
| Pair Android away from home | `3` shows the public QR code. [Set up a relay](deploy/relay/README.md) first. Requires Android 10 or later. |
| Disconnect every phone for now | `8` pauses or resumes remote access and keeps pairings. |
| Start sessions from Android or Web | `7` lets you choose working directories on this computer. |
| Leave the services running | `0` hides the overview or QR. You can also close the terminal window. |
| Stop connection services | `q` stops Web, LAN and the relay connection. The Bridge, discovery and agents keep running. |

`deskhelm stop` stops session discovery only. Opening the menu again restarts it.

**Web, LAN and a configured relay can run together.** Switching pages invalidates
the previous unused QR code. Codes last two minutes. When you see **已过期** or
**已失效**, press Enter or enter `6` for a fresh code. If scanning is difficult,
enter `4` for the pairing link and tap **粘贴配对码** in the app. Enter `5` to manage
paired devices. Keep sign-in links, QR codes and pairing links private.

Pair each computer separately. A paired phone can reconnect at the same address and port.
[Switch computers and recover drafts](android/README.md#browse-sessions-and-switch-computers)

### Start a session from Android or Web

1. Install Kitty and your agent on the Linux desktop. Run `deskhelm` and enter `7`. No directories are shared by default.
2. For `~/project`, enter `1` to select it and `1` again to confirm. For another location, enter `2`, browse by number and confirm the selected directory. The first root appears as **work**.
3. Choose **新建会话** in the Android header or Web sidebar. Browse from **work** to your project. On Android, tap **使用当前目录**. Select an agent and press **创建会话**. Send your first prompt once the session opens.

**Confirmed grants take effect immediately and persist on this computer.**
Authenticated users on every enabled connection, including a public relay,
can browse these roots and their subdirectories and start agents there.
Use `7` again to add more roots or select a saved root by number and confirm
its removal. Existing sessions continue. [Launch scope and limits](docs/decisions/0061-operator-directory-browser.md)

### Claude Code access

Claude sessions created from Web or Android in an authorized directory use Claude’s default approvals, not a read-only sandbox. On supported versions, confirm full access at creation or use the selector beside the composer while idle with no outstanding requests or queued messages. Wait for Claude to confirm the change. Switch back to default approvals explicitly; disconnecting does not restore them.

Any authenticated operator, including over a relay, can change access on supported managed sessions without a launch directory grant. Full access allows commands, network access and writes outside the directory without approval. Ordinary foreground terminals and discovery-only sessions do not offer this control. [Claude access rules](docs/decisions/0071-claude-thread-access.md)

### Change access in the current Codex session

Use the access selector beside the composer on Web or Android. Choose read-only or workspace write with on-request approvals, or confirm full access. Wait for the new mode before sending a prompt. The session must be idle with no open requests or queued messages. No `--yolo` restart or change to Codex defaults is required.

**Any authenticated operator, including over a relay, can change access on supported sessions without a launch directory grant.** Full access allows commands, network access and writes outside the workspace without approval. Discovery alone or a custom policy does not enable switching. Check the terminal if access is unknown. [Switching rules](docs/decisions/0070-codex-thread-access.md)

### Choose Codex access for a new session

Once you grant a working directory, the access selector is available automatically. No additional startup flag is needed. Each new Codex session defaults to a read-only sandbox with on-request approvals.

Choose **新建会话 → Codex → 访问权限 → 完全访问** and confirm when creating the session. This starts Codex with `--yolo`. **Every authenticated operator on the enabled listeners can use this option**, including over a relay. Codex can run commands, use the network and modify files outside the selected directory without approval, with your OS account's privileges. It is not remembered for the next launch and does not change existing sessions. [Access rules](docs/decisions/0069-codex-launch-access.md)

### Updates

Update the workstation first by rerunning the installer. Finish active work before restarting the workstation to load the new Bridge and hosts. Run `deskhelm` and refresh your browser. Android checks for verified releases every 12 hours; open **设置 → 关于 DeskHelm** to check manually, install a downloaded update, review release notes or turn off automatic updates. [Update details](android/README.md#automatic-updates)

### Find a missing QR code or resolve a busy port

- **Lost the window?** Run `deskhelm` in any terminal and enter `2` or `3`. The services stay up when you close the menu. Run the same command after rebooting.
- **Upgrading from v0.7.0 or switching from standalone commands?** In the original terminals, enter `q` in the old `serve`, `pair`, `relay` or `link` menu, or press Ctrl+C in standalone `web`. Keep agent terminals open. Run `deskhelm` once the old listeners exit.
- **Another program owns a port?** The overview identifies the affected connection. Other connections keep working. To change ports, stop the current services with `q`, then run `deskhelm --web-port 8876 --lan-port 8877`. Web defaults to `8766` and LAN to `8767`. Pair again if the LAN address or port changes.
- **No LAN address?** Check that both devices share a network. At startup, add `--host 192.168.1.20`, replacing the example with the computer's Wi-Fi or Ethernet IPv4.

<details>
<summary>Local connections and one-time directory grants</summary>

Enter `3` to list your public gateways, then enable, disable or pair each one. The
choice is kept, and enabled gateways connect whenever you run `deskhelm`.
Add `--no-relay` to connect none of them for one run or `--no-lan --no-relay` for Web alone.
Reopening the menu preserves the running configuration. Stop it with `q` before changing flags.

```sh
deskhelm --no-relay --launch-root work="$HOME/project"
```

Explicit grants override saved directories for this run. Repeat `--launch-root`
for multiple roots. Use `--launch-project demo="$HOME/project/demo"` to allow
one exact directory. For separate grants per connection, use standalone
`deskhelm web`, `deskhelm pair` or `deskhelm link`. [CLI reference](bridge/README.md)

</details>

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
| **Claude Code** | Send text, answer questions, handle one-time permissions and interrupt a running turn. When idle, switch the model or reasoning effort. Claude saves these settings for new sessions. Attach a file or photo in a foreground session. Claude may ask for permission to read it. Use the native terminal for slash commands. |
| **Grok CLI** · experimental | Use the ACP adapter through `deskhelm agent grok`. Native same-session resume is still being verified. |

On updated hosts, Android and Web automatically load thumbnails for session
images and project-local Markdown images in completed replies. Tap to zoom.
Previews depend on what the runtime reports, expire with the recent window
or earlier under storage pressure, and are limited to 8 MiB per image. External
HTTPS images still require a tap. [Image handling](docs/decisions/0065-session-images.md)

When Claude calls `AskUserQuestion`, open the session and answer each item
on the **Agent 在提问** card. Check multiple options where marked **可多选**
or type your own answer under **其他回答**. Tap **提交回答** once to continue
the turn. Answering in the terminal also closes the form. For sessions
opened before the update, finish any pending question in the terminal and
restart or resume Claude to load this feature. [Claude questions](docs/decisions/0063-claude-operator-questions.md)

A message sent while an agent is working waits until the turn ends. With Codex
and Claude Code, choose **立即发送** (send now) to add it to the running turn
instead; Claude Code reads it after its next tool step. You can withdraw a
waiting message, and it returns to the composer. Messages sent while a session is
starting wait too. If an agent asks a question but doesn't wait for the answer,
your message goes straight through once no turn is running. [How queued messages work](docs/decisions/0059-queued-prompts-and-send-now.md)

**What does 正在重连 (reconnecting) mean?** Leave the original terminal open.
DeskHelm pauses controls while it checks the connection. The running Bridge
keeps recent messages in memory for up to two minutes after disconnect.
Controls return when the same session reconnects. A Bridge restart clears
this window. Check the terminal before resending anything with an unknown
outcome.

**Why does a session say 仅发现 (discovered only)?** Run `deskhelm` first,
then start `codex` or `claude` in a [terminal with shell integration](#start-codex-in-any-terminal-on-linux).
An independently started session stays in its original terminal. To continue
an eligible Claude conversation, expand **如何继续原对话？** on its row.
[Claude handoff](docs/decisions/0056-claude-native-session-handoff.md)

## Designing extensions

The public plugin interface is in design. Examples include a Pi agent adapter,
a read-only approval inbox, an explicitly addressed group bot, and workstation
voice or hardware controls. [Extension design](docs/product/README.md) · [Current adapters](adapters/README.md) · [Protocol](protocol/deskhelm-v2.md)

## License

DeskHelm is available under the [MIT License](LICENSE).
