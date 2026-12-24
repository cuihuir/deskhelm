<h1 align="center"><img src="bridge/deskhelm_web/assets/icon.svg" alt="" width="36" height="36" align="absmiddle">&nbsp; DeskHelm</h1>

<p align="center"><strong>Continue your Codex or Claude Code session from your phone.</strong><br>
Your agent runs in its native Linux terminal. Android and Web give you a second way in.</p>

<p align="center">
  <a href="#install-on-linux"><strong>Install on Linux</strong></a> &nbsp;·&nbsp;
  <a href="WINDOWS.md"><strong>Windows preview</strong></a> &nbsp;·&nbsp;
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

When your agent pauses to run a command, your phone shows what it wants to do.
Approve it once, read the result, then keep typing in the original terminal.
After you close the session, the vendor's own resume command brings back the conversation.
Opening a client, reading a diff, or reconnecting uses zero extra model turns.

## Install on Linux

```sh
curl -fsSL https://github.com/cuihuir/deskhelm/releases/latest/download/install.sh | bash
```

Starting in 0.9.0, run `deskhelm` to open the connection menu. If your
scripts use `deskhelm serve`, replace it with `deskhelm` and keep the same
options. To install from source, run `bash install.sh` from this checkout.

The installer sets up DeskHelm for your user in `~/.local/bin`. Install the signed
**DeskHelm.apk** on Android 8.0 or later. Switching from a differently signed test APK
requires fresh pairing codes. [Release downloads and checksums](https://github.com/cuihuir/deskhelm/releases/latest) · [Android installation guide](android/README.md#install-the-release)

**Android auto-update** is available from 0.8.0. On older versions, install
the latest signed APK manually once.
The app then checks GitHub for a stable release every 12 hours and tries to
install verified updates in place. Allow DeskHelm to install apps when
prompted and confirm if Android asks. In **设置 → 关于 DeskHelm** you can
disable **自动更新** or tap **检查更新** to check now. [Update details](android/README.md#automatic-updates)

From 0.9.2, manual checks preview the changes before installation. After an
automatic upgrade, the app shows changes you have not already reviewed.
Read them offline under **设置 → 关于 DeskHelm → 本次更新**.

**Upgrading the workstation?** Run the installer again.
After your current work finishes, you can restart the workstation so the Bridge
and Claude sessions load the update. Run `deskhelm`
and refresh any open browser tabs. [Switching from the old menu](#find-a-missing-qr-code-or-resolve-a-busy-port)

**From 0.9.4, update the workstation before the Android app.** If the app updated
itself first, the stop, **立即发送** (send now) and model controls stay hidden until
the workstation catches up. Run the installer, enter `q` in the connection menu,
then run `deskhelm` again. Agent sessions keep running.

**Run `deskhelm`** to start any missing local services and [open the connection menu](#connect-your-phone-or-browser).
Enter `2` for the Wi-Fi QR code or `0` to hide the menu and keep the services running.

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

With 0.11.0, start a new managed terminal before using `/fork` or `/bg`.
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

### Find a missing QR code or resolve a busy port

- **Lost the window?** Run `deskhelm` in any terminal and enter `2` or `3`. The services stay up when you close the menu. Run the same command after rebooting.
- **Upgrading from v0.7.0 or switching from standalone commands?** In the original terminals, enter `q` in the old `serve`, `pair`, `relay` or `link` menu, or press Ctrl+C in standalone `web`. Keep agent terminals open. Run `deskhelm` once the old listeners exit.
- **Another program owns a port?** The overview identifies the affected connection. Other connections keep working. To change ports, stop the current services with `q`, then run `deskhelm --web-port 8876 --lan-port 8877`. Web defaults to `8766` and LAN to `8767`. Pair again if the LAN address or port changes.
- **No LAN address?** Check that both devices share a network. At startup, add `--host 192.168.1.20`, replacing the example with the computer's Wi-Fi or Ethernet IPv4.

<details>
<summary>Local connections and one-time directory grants</summary>

Add `--no-relay` to skip the public relay or `--no-lan --no-relay` for Web alone.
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

## Try the Web demo

Run `deskhelm simulate` in one terminal and `deskhelm` in another. Open the
Web link from the overview, select the demo session and send `approve`. You'll see a scripted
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

## License

DeskHelm is available under the [MIT License](LICENSE).
