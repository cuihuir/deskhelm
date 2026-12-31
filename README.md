<h1 align="center"><img src="bridge/deskhelm_web/assets/icon.svg" alt="" width="36" height="36" align="absmiddle">&nbsp; DeskHelm</h1>

<p align="center"><strong>Keep your coding agents within reach.</strong><br>
Start at your computer. Continue the same session on your phone or in a browser.</p>

<p align="center">
  <a href="#install-on-windows"><img src="docs/images/platform-windows.svg" height="38" alt="Windows preview"></a>&nbsp;
  <a href="#install-on-linux"><img src="docs/images/platform-linux.svg" height="38" alt="Linux"></a>&nbsp;
  <a href="https://github.com/cuihuir/deskhelm/releases/download/v0.15.3/DeskHelm-0.15.3-android.apk"><img src="docs/images/platform-android.svg" height="38" alt="Android"></a>&nbsp;
  <a href="#connect"><img src="docs/images/platform-web.svg" height="38" alt="Web"></a>
</p>

<p align="center"><a href="#get-started">Get started</a> &nbsp;·&nbsp; <a href="docs/guide.md">Guide</a> &nbsp;·&nbsp; <a href="https://github.com/cuihuir/deskhelm/releases/latest">Downloads</a> &nbsp;·&nbsp; <a href="README.zh-CN.md">简体中文</a></p>

<p align="center">
  <picture>
    <source media="(max-width: 600px)" srcset="docs/images/readme-deskhelm-en-mobile.webp">
    <img src="docs/images/readme-deskhelm-en.webp" width="100%" alt="DeskHelm Web and the Android app showing the same Codex conversation and its format_duration Python function.">
  </picture>
</p>

DeskHelm connects to the Codex, Claude Code and Grok sessions you already run. It does not replace them or stream your screen.

- **The same session.** Start at the keyboard, carry on from the phone, and return to the terminal or desktop app.
- **Runs on your computer.** The agent and its history stay with the vendor's own tool. Looking or reconnecting never starts a model turn.
- **Encrypted to the phone.** Pair on your local network, or go through a gateway you host yourself.

## What it looks like

<p align="center">
  <picture>
    <source media="(max-width: 600px)" srcset="docs/images/readme-images-en-mobile.webp">
    <img src="docs/images/readme-images-en.webp" width="100%" alt="Two phones: a Codex reply with weather app designs, and one design open full screen.">
  </picture>
</p>

<p align="center">
  <picture>
    <source media="(max-width: 600px)" srcset="docs/images/readme-approval-en-mobile.webp">
    <img src="docs/images/readme-approval-en.webp" width="100%" alt="A phone asking to approve git push origin v1.4.0, and the same request as an Android notification with buttons to allow it once or refuse.">
  </picture>
</p>

<p align="center">
  <picture>
    <source media="(max-width: 600px)" srcset="docs/images/readme-subagents-en-mobile.webp">
    <img src="docs/images/readme-subagents-en.webp" width="100%" alt="The Web page and the phone showing three subagents that check tests, documents and security.">
  </picture>
</p>

<p align="center">Real interfaces with scripted conversations. Every interface is available in English and Simplified Chinese.</p>

## Get started

Set up the computer that runs your agent, then connect the phone.

### Install on Windows

Preview for the Codex desktop app. Needs 64-bit Windows 10 or later, tested on Windows 11 only.

1. Run [DeskHelm-0.15.3-windows-x64-setup.exe](https://github.com/cuihuir/deskhelm/releases/download/v0.15.3/DeskHelm-0.15.3-windows-x64-setup.exe). It is not code signed yet, so Windows may warn you. Compare its SHA-256 with the [release page](https://github.com/cuihuir/deskhelm/releases/latest).
2. Open DeskHelm and follow the button on the overview page until Codex is linked.
3. Quit Codex completely, then open it again.

### Install on Linux

Download [DeskHelm-0.15.3-linux-x86_64.AppImage](https://github.com/cuihuir/deskhelm/releases/download/v0.15.3/DeskHelm-0.15.3-linux-x86_64.AppImage), allow it to run as a program (in its file properties, or with `chmod +x`) and open it. It installs DeskHelm for your user, adds it to the application menu and opens the desktop manager. It runs on Fedora, Debian 12, Ubuntu 22.04 and later.

Without a desktop, or if you prefer a command:

```sh
curl -fsSL https://github.com/cuihuir/deskhelm/releases/latest/download/install.sh | bash
```

Open a new terminal in your project and start `codex` or `claude` as usual. Run `deskhelm` in another terminal when you want to connect a phone or browser.

### Connect

1. Install [DeskHelm-0.15.3-android.apk](https://github.com/cuihuir/deskhelm/releases/download/v0.15.3/DeskHelm-0.15.3-android.apk) on the phone.
2. Show the pairing code. On Windows open **Connections → Pair a phone**. On Linux run `deskhelm` and enter `2`.
3. Scan it with the app while both devices are on the same network.

For a browser on the same computer, open the Web link that DeskHelm shows. To connect from another network, [set up your own gateway](docs/guide.md#connect-from-anywhere).

<p align="center">
  <picture>
    <source media="(max-width: 600px)" srcset="docs/images/readme-manager-en-mobile.webp">
    <img src="docs/images/readme-manager-en.webp" width="100%" alt="The DeskHelm desktop manager with local services, Web, local network, gateway, sessions and paired devices.">
  </picture>
</p>

<p align="center">The desktop manager comes with the Windows installer and is <a href="docs/guide.md#desktop-manager">optional on Linux</a>. Sample data.</p>

## What is supported

| | Linux | Windows preview |
| --- | --- | --- |
| **Agents** | Codex, Claude Code, Grok (experimental) | Codex desktop app |
| **Share one live session with the phone** | ✓ | ✓ |
| **Local network and your own gateway** | ✓ | ✓ |
| **Start sessions from the phone or Web** | ✓ | Not yet |

The phone needs Android 8.0, or Android 10 to connect through a gateway. What you can do differs by agent, see [agent support](docs/guide.md#agent-support).

Planned: Claude Desktop, DeepSeek Harness and an invitation-only relay. [Product direction](docs/product/README.md)

## How it works

<p align="center">
  <img src="docs/images/session-travel.svg" width="720" alt="The native agent asks to run tests. DeskHelm forwards the request to Android and Web. Allow once travels back to the same agent, which runs the tests and sends the result to both screens.">
</p>

A small service on your computer passes requests and answers between the agent and your screens. Answer in one place and the request closes everywhere. It keeps only recent activity, in memory. [Architecture](docs/architecture/native-session-control.md)

## Learn more

- **Use it**: [Guide](docs/guide.md) · [Android app](android/README.md) · [Host a gateway](deploy/relay/README.md)
- **Control access**: [Codex](docs/guide.md#change-access-in-the-current-codex-session) · [Claude Code](docs/guide.md#claude-code-access) · [Working directories](docs/guide.md#start-a-session-from-android-or-web)
- **Build on it**: [Protocol](protocol/deskhelm-v2.md) · [Adapters](adapters/README.md) · [Command line](bridge/README.md)

Every paired device can operate your agents, so keep pairing codes and sign-in links private.

## License

[MIT](LICENSE)
