<h1 align="center"><img src="bridge/deskhelm_web/assets/icon.svg" alt="" width="36" height="36" align="absmiddle">&nbsp; DeskHelm</h1>

<p align="center"><strong>One place to follow coding agents and act on their requests.</strong><br>
Start at your computer. Continue the same session on Android or the Web.</p>

<p align="center">
  <a href="#install-on-linux"><img src="docs/images/platform-linux.svg" height="38" alt="Linux"></a>&nbsp;
  <a href="#install-on-windows"><img src="docs/images/platform-windows.svg" height="38" alt="Windows preview"></a>&nbsp;
  <a href="https://github.com/cuihuir/deskhelm/releases/latest/download/DeskHelm.apk"><img src="docs/images/platform-android.svg" height="38" alt="Android"></a>&nbsp;
  <a href="#connect-your-phone-or-browser"><img src="docs/images/platform-web.svg" height="38" alt="Web"></a>&nbsp;
</p>

<p align="center">
  <a href="https://github.com/cuihuir/deskhelm/releases/latest/download/DeskHelm-Setup.exe"><strong>Download for Windows</strong></a> &nbsp;·&nbsp;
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

## Finish the work away from your desk

These are the real app and page with a scripted conversation.

<table>
  <tr>
    <td width="50%" align="center" valign="top"><img src="docs/images/phone-image.webp" width="320" alt="A Codex reply on the phone showing a weather app design."><br><strong>See images on the phone</strong><br>Designs, screenshots and charts from the agent appear right in the reply.</td>
    <td width="50%" align="center" valign="top"><img src="docs/images/phone-image-full.webp" width="320" alt="The weather app design filling the phone screen."><br><strong>Open them full screen</strong><br>Look at the original, then reply with what to change.</td>
  </tr>
  <tr>
    <td width="50%" align="center" valign="top"><img src="docs/images/phone-approval.webp" width="320" alt="An approval request on the phone with the command git push origin v1.4.0 and buttons to allow it once or refuse."><br><strong>Approve one step</strong><br>Read the command, then decide. If you answer at the computer first, the request on the phone closes.</td>
    <td width="50%" align="center" valign="top"><img src="docs/images/phone-subagents.webp" width="320" alt="The subagent page on the phone with three tabs for tests, documents and security."><br><strong>Follow every subagent</strong><br>Swipe left for each one’s task, commands and replies.</td>
  </tr>
</table>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/web-subagents-dark.webp">
    <img src="docs/images/web-subagents-light.webp" width="100%" alt="The Web page with Codex, Grok and Claude sessions on the left, the conversation with an image in the middle and three subagents on the right.">
  </picture><br>
  <sub>On the Web, sessions from different vendors, the conversation and its subagents share one screen.</sub>
</p>

## What works where

The **computer** runs the agent. The **phone and browser** follow and control it.

| | <img src="docs/images/platform-linux.svg" height="30" alt="Linux"> | <img src="docs/images/platform-windows.svg" height="30" alt="Windows"><br>preview |
| --- | --- | --- |
| Agents | Codex, Claude Code and Grok in the terminal | The Codex desktop app (ChatGPT) |
| Computer and phone share one live session | ✓ | ✓ |
| Pair on the local network | ✓ | ✓ |
| Connect from anywhere through [your own gateway](#connect-from-anywhere) | ✓ | ✓ |
| Start sessions from Android or Web | ✓ | Not yet |
| Managed with | A terminal menu or the desktop manager | The desktop manager |

| Control it from | Needs |
| --- | --- |
| <img src="docs/images/platform-android.svg" height="30" alt="Android"> | Android 8.0 or later, Android 10 for connections from anywhere. Has notifications, images and attachments. |
| <img src="docs/images/platform-web.svg" height="30" alt="Web"> | A browser on the computer that runs DeskHelm. Nothing to install. |

The Web page, the app and the desktop manager are in Chinese. [Agent support](#agent-support) · [How it works](#how-a-session-travels)

**Planned, not shipped:** Claude Desktop Code and DeepSeek Harness sessions, and an invitation-only relay. [Product direction](docs/product/README.md)

## Install

Set up the computer first. Then install the signed [DeskHelm.apk](https://github.com/cuihuir/deskhelm/releases/latest/download/DeskHelm.apk) on the phone (Android 8.0 or later, Android 10 for connections from anywhere). [All files and checksums](https://github.com/cuihuir/deskhelm/releases/latest) · [Android installation guide](android/README.md#install-the-release)

### Install on Windows

Needs 64-bit Windows 10 or later and the Codex desktop app. So far it has been tested on Windows 11 only.

1. Run [DeskHelm-Setup.exe](https://github.com/cuihuir/deskhelm/releases/latest/download/DeskHelm-Setup.exe). It needs no administrator. It is not code signed, so Windows may warn about an unknown publisher. Check the SHA-256 on the release page first.
2. Open DeskHelm and follow the button on the overview page: start the connection service, allow local connections, link Codex (**接入 Codex**). Allowing local connections asks for administrator consent once.
3. Quit Codex completely, open it again and open a conversation.
4. On the **连接** (connections) page choose **配对手机** (pair a phone) and scan the code with the app.

Linking only sets your user's `CODEX_CLI_PATH`. It does not modify Codex, and the settings page turns it off. A Codex update may break the link. If it does, turn it off and Codex starts as it did before.

### Install on Linux

```sh
curl -fsSL https://github.com/cuihuir/deskhelm/releases/latest/download/install.sh | bash
```

The launcher goes to `~/.local/bin`. To install from a checkout, run `bash install.sh`. Then run `deskhelm`. It starts the local services and [opens the connection menu](#connect-your-phone-or-browser), where `2` shows the QR code. WSL works as Linux.

### Desktop manager

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/desktop-dark.webp">
    <img src="docs/images/desktop-light.webp" width="720" alt="The DeskHelm desktop manager's overview with local services, Web, local network, gateway, sessions and paired devices.">
  </picture><br>
  <sub>Sample data. Choose light, dark or the system's style in settings.</sub>
</p>

A window for starting the service, pairing phones, connecting a gateway, listing sessions and pausing remote access. Closing it leaves it in the tray, and phones stay connected. The Windows installer includes it. On Linux it is optional and shares its settings with the terminal menu. Download [DeskHelm-linux-x86_64.tar.gz](https://github.com/cuihuir/deskhelm/releases/latest/download/DeskHelm-linux-x86_64.tar.gz), then run:

```sh
tar -xzf DeskHelm-linux-x86_64.tar.gz
DeskHelm/deskhelm-desktop --install
```

### Updates

- **Windows:** the manager checks every 12 hours. Choose **更新** (update) and it installs and reopens without interrupting Codex. Version 0.13.0 needs one manual install.
- **Linux:** run the installer again, finish active work and restart the computer. Then run `deskhelm` and refresh your browser. The desktop manager is a separate download.
- **Android:** the app checks every 12 hours and offers a verified update. Check by hand or turn this off under **设置 → 关于 DeskHelm**. [Update details](android/README.md#automatic-updates)

### Try the Web demo

On Linux, run `deskhelm simulate` in one terminal and `deskhelm` in another. Open the
Web link from the overview, select the demo session and send `approve`. You'll see a scripted
tool request you can approve and a result you can read. The demo needs no agent account.

### Start at login on Linux

Run `deskhelm init` and enter `1` to enable or `2` to disable it. It is off by default. It starts
only the local services and session discovery. Run `deskhelm` when you want Web, local network or
gateway connections. Without systemd, run `deskhelm --background` by hand.

## Connect your sessions

On Windows, conversations open in the linked Codex app appear on the phone by themselves. The rest of this section is for Linux terminals.

### Start Codex in any terminal on Linux

With the vendor CLI installed, enable the shell integration once. Bash users can
substitute `bash` for `zsh`.

```sh
deskhelm shell-init --install zsh
```

Open a new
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

**In the desktop manager, open 连接 and choose 配对手机.** In a Linux terminal, one command starts DeskHelm, finds the menu again and shows a new QR code.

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
| Pair Android away from home | `3` shows the public QR code. [Prepare a gateway](#connect-from-anywhere) first. |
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

### Connect from anywhere

<p align="center"><strong>Phone</strong> &nbsp;—encrypted→&nbsp; <strong>Your gateway</strong> &nbsp;←encrypted—&nbsp; <strong>Your computer</strong></p>

When the phone and the computer are on different networks, both connect to a public Linux server of your own, which forwards the traffic. Conversations are encrypted between the phone and the computer. The server sees only timing and volume. DeskHelm does not offer a public server yet.

1. **Deploy the gateway.** On a Linux computer run `deskhelm relay setup USER@SERVER_IP` and open the ports it names in the server's firewall. [Deployment guide](deploy/relay/README.md)
2. **Connect the computer.** On that Linux computer run `deskhelm` and enter `3` to enable the gateway. For a Windows computer, create an invitation there and paste it under **公网网关** (gateway) in the Windows manager:

   ```sh
   deskhelm relay invite USER@SERVER_IP --port 28769
   ```

3. **Pair the phone** through that gateway.

Give each computer its own port and open it in the firewall. An invitation holds a private key. Treat it like a password and use it on one computer.

### Phone notifications

<p align="center"><img src="docs/images/phone-notification.webp" width="420" alt="An Android notification asking to approve git push origin v1.4.1, with buttons to allow it once or refuse."></p>

Turn on **会话通知** under **设置 → 通知** in the app to hear about approvals, questions and finished turns. Approve or reject on the notification. The lock screen shows the state only. It is off by default. Some phones restrict background apps, and the settings page shows how to allow it. [Details](docs/decisions/0076-session-notifications.md)

### Start a session from Android or Web

This works with Linux computers only for now.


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

### Find a missing QR code or resolve a busy port on Linux

- **Lost the window?** Run `deskhelm` in any terminal and enter `2` or `3`. The services stay up when you close the menu. Run the same command after rebooting.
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

## Agent support

| Agent | What you can do from Android or Web |
| --- | --- |
| **Codex** · alpha | Linux terminals and the Windows desktop app. Send prompts, review diffs, and answer supported approvals and questions. When the session supports them, you can also attach files or photos and change the model or reasoning effort. |
| **Claude Code** | Send text, answer questions, handle one-time permissions and interrupt a running turn. When idle, switch the model or reasoning effort. Claude saves these settings for new sessions. Attach a file or photo in a foreground session. Claude may ask for permission to read it. Use the native terminal for slash commands. |
| **Grok CLI** · experimental | Use the ACP adapter through `deskhelm agent grok`. Native same-session resume is still being verified. |

**Subagents.** When Claude or Codex starts subagents, tap the count above the composer or swipe left to read their replies and commands. This view is read only.

**Images.** Android and Web show session images and project images that a reply names. Tap to zoom. They are limited to 8 MiB each and expire with the recent window. External images load only after a tap. [Image handling](docs/decisions/0065-session-images.md)

When Claude calls `AskUserQuestion`, open the session and answer each item
on the **Agent 在提问** card. Check multiple options where marked **可多选**
or type your own answer under **其他回答**. Tap **提交回答** once to continue
the turn. Answering in the terminal also closes the form. [Claude questions](docs/decisions/0063-claude-operator-questions.md)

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

**Why does a session say 仅发现 (discovered only)?** This applies to Linux. Run `deskhelm` first,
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
