# DeskHelm for Android

The native DeskHelm operator app pairs with the Linux host over local Wi-Fi
or through a configured public relay. It supports Android 8.0 (API 26) and
later. Relay pairing requires TLS 1.3, available on Android 10 and later.

## Install the release

Download **DeskHelm-0.15.0-android.apk** on your phone and open it to install. Get the Linux
host installer from the same release. [Android download](https://github.com/cuihuir/deskhelm/releases/download/v0.15.1/DeskHelm-0.15.0-android.apk) · [Linux setup](../README.md#install-on-linux)

Android can upgrade an existing installation and keep its saved pairings
when both APKs use the same signing key. If you used a differently signed
debug or test build, keep it installed until you can generate a fresh pairing
code on each workstation. Uninstalling erases the app's local data, including
its saved pairings and Keystore keys. After switching to the signed release,
pair again and revoke the old device credentials from each host's pairing
terminal.

## Automatic updates

If your app predates 0.8.0, install the latest public APK manually once.
From 0.8.0, **Settings → About DeskHelm → Automatic updates** is on by default. The app
checks the public GitHub latest release at startup when due and schedules a
network job every 12 hours. Android can delay background jobs. Use **Check for updates**
to open **App update** immediately. It shows the check, downloaded size and
percentage, then APK verification. **Hide** hides the dialog without stopping
the download. **View progress** reopens the same task without starting another one.
The updater does not use the workstation or its credentials.

From 0.9.2, manual checks show a short list of changes from the verified APK
before installation. Choose **Install now** to open the system installer or **Later** to defer.
A deferred or rejected installation keeps **Install update** available while the
verified download is cached in this process. Retrying rechecks the digest.
Manual installs request user confirmation; automatic checks still allow
unattended installation when Android permits it.
When Android needs permission, the same list appears above **Allow**.
Automatic updates still install without an extra confirmation where allowed.
On the first launch after an upgrade, the app shows changes you have not
already reviewed. The current list remains available offline in
**Settings → About DeskHelm → What’s new**. When upgrading from 0.9.1 or earlier,
the first list appears after installation.

If prompted, allow DeskHelm to install apps from this source, then return.
On Android 12 and newer the app requests an unattended update. Android may
still require confirmation. Android 8–11 normally shows the installer.
Pairings stay in place. Finish pending actions and send or clear drafts if
installation is deferred. This updates the Android app only.

The updater accepts a stable `vX.Y.Z` tag with an uploaded `DeskHelm-0.15.0-android.apk`
and GitHub SHA-256 digest. It checks size, digest, package name, release
build, signing identity and increasing Android version code before using
PackageInstaller. A debug build cannot switch to the public signing key.
Run `sh android/tests/check-pairing.sh` for pairing and updater checks.

## Build and install

Use JDK 17 or 21 and install Android SDK Platform 35, Build Tools 35.0.0,
and Platform Tools. Open `android/` in Android Studio, or set `JAVA_HOME`
and `ANDROID_HOME` for the command line. From the repository root run

```sh
android/gradlew -p android :app:assembleDebug
adb -d install -r android/app/build/outputs/apk/debug/app-debug.apk
```

The wrapper pins Gradle 8.11.1 and the app uses Android Gradle Plugin 8.10.1.
On Windows invoke `android\gradlew.bat` for the Gradle command.
Run `sh android/tests/check-pairing.sh` with the JDK and Android SDK to check
invitation parsing, saved pairing modes, and the relay TLS socket policy.

User-visible text lives in `res/values` (English) and `res/values-zh` (Chinese),
never in the Java sources. The same script fails when a text or placeholder is
missing in one language or a Chinese literal remains. Each version updates both
`update-notes.txt` (Chinese) and `update-notes.en.txt`, with the same number of
lines. An English line has at most 100 characters.

## Pair over Wi-Fi

1. Connect the phone and computer to the same reachable LAN. On the computer
   start your agent as usual, for example with `deskhelm codex`. For an
   isolated demo use `deskhelm simulate`.
2. In a second terminal run `deskhelm`, then enter `2` for LAN pairing. The host requires the
   `openssl` command. The Linux installer includes QR generation. If
   DeskHelm cannot select a LAN address, pass
   `--host <computer-LAN-IPv4>`. The default TCP port is 8767. The phone
   must be able to reach it through your local network and firewall.
3. In the Android app, tap **Scan pairing QR code**, allow camera access and scan the
   terminal. The QR grants operator access to the selected Bridge for the
   device that redeems it first. Press Enter in the terminal to replace an
   expired code. For manual entry, enter `4` in the pairing terminal and
   use **Paste pairing code** in the app.
4. Keep the agent running. Use `0` to hide the connection menu and
   `deskhelm` to reopen it. Paired phones can reconnect at the same
   address and port. Enter `5` on the QR screen to see devices. Choose the device by number
   and confirm with `1` to disconnect it and invalidate its credential.
   Enter `q` to stop the connections managed by the menu.

## Pair through a public relay

[Configure your relay](../deploy/relay/README.md) and save the workstation
launcher. Start `deskhelm` and enter `3`. To run a standalone relay
without the connection menu, use this command instead.

```sh
deskhelm link --relay PUBLIC_IPV4 --port ROUTE_PORT --ssh-port SSH_PORT \
  --identity PRIVATE_KEY_FILE --known-hosts TRUSTED_KNOWN_HOSTS_FILE
```

Scan the QR with **Scan pairing QR code**, or paste the full invitation with
**Paste pairing code**. The phone reaches a dedicated public IPv4 address and port
and authenticates the Linux host's certificate before exchanging the code.
The relay forwards encrypted traffic to the host. The saved pairing can
reconnect while the host's pairing listener and relay route are up.

## Browse sessions and switch computers

After synchronization, the app opens a conversation or shows an empty state.
On a Linux host with native discovery running (`deskhelm`), the drawer
groups ordinary terminal sessions under **Discovered only**. Expand the group
to see which sessions are online. Their messages and controls are unavailable.
Tap a row for the startup order without switching conversations or losing a draft.
Run `deskhelm` first, then start Codex or Claude Code in a terminal with shell
integration. To continue a verified Claude conversation, expand **How do I continue this conversation?**
and tap **Copy command**. Copy it while the row is visible, exit Claude,
then run the command in the same project on the workstation. The new
interactive row continues that Claude conversation.
[Claude Code handoff](../docs/guide.md#continue-a-claude-code-session)

If the host has
only discovered sessions, the app starts with no conversation selected.
Codex terminals started with the host's shell integration appear in the
interactive session list. See [host setup](../docs/guide.md#start-codex-in-any-terminal-on-linux).
Tap the menu or swipe right within the conversation to open the session
drawer. The drawer puts pending requests first. Tap a request to open its
conversation and jump to the request. Swipe left within the drawer, tap
outside it, or press Android Back to close it. Scrollable code blocks,
editing gestures, and Android's edge Back gesture keep their own touch areas.

Scroll up in a conversation to read earlier replies without following new
messages. Tap the floating down arrow (**Back to the latest message**) above the composer
to jump to the latest reply and resume following. It hides near the bottom.

In **Needs you**, each question shows its first title and the number of
questions if grouped. Tap **Answer needed** to jump to the corresponding form.
**Answer in the computer’s terminal** means the phone cannot submit that request. For Codex,
use the form to associate an answer with its question. A regular chat
message does not identify which pending question to close.

If you handled a non-blocking question elsewhere, tap **×** beside it in
**Needs you** or on its question card. Android and Web keep the question
marked as handled. This clears the shared reminder without sending a
reply. Blocking questions and approvals have no such button.

When Claude Code calls `AskUserQuestion`, answer each item in **The agent has a question**.
Questions marked **(choose any)** start with no options checked. Select one or
more options, add a written answer under **Other answer** if needed and tap
**Submit answer**. Answering in the Claude terminal also closes the form.

Settings, the computer picker and New slide in from the right. Drag the
page to the right to reveal the screen you came from. Release after a short
drag to stay on the page. The toolbar arrow and Android Back also return one
level. Back from pairing another computer takes you to the computer picker.

In Settings, **Appearance** offers **Follow system** (the default), **Light**
and **Dark** for this app. **Language** offers **Follow system** (the default),
**简体中文** and **English**. A Chinese system shows Chinese and any other system
English. Both choices persist on the device across restarts and keep the selected
session and drafts. The app asks the computer for the same language, so its
messages match. ([ADR 0082](../docs/decisions/0082-interface-languages.md))
**About DeskHelm** shows the installed version. Completed agent replies support headings, emphasis, code,
lists, quotes, links and compact tables. A Markdown image displays its
description and host. Tap **View image** to load a PNG, JPEG or WebP directly
over HTTPS. Tap **Hide image** to release the preview. Image downloads are
limited to 4 MiB, 8192 pixels per side and 16,777,216 source pixels.

Session images are separate from external links. The app requests thumbnails
only when the image is visible, using the selected computer's authenticated
connection. Tap a thumbnail or **View original** for a full-screen view. Tap once
anywhere on the image to return to the conversation. Pinch or double-tap to
zoom; double-tap again to fit. Dragging pans a zoomed image or closes a fitted
image on release. Back and **Close** also close the viewer. Originals are
limited to 8 MiB and decoded at screen scale; GIF previews are still images.
A thumbnail can expire when the conversation window or image store rolls
over. Switching computers or leaving the app clears the preview. An external
HTTPS image still requires an explicit tap and never uses pairing credentials.

In portrait the draft spans the composer, with model and send controls in a
row underneath. In landscape the editor fits on one line. When a docked
keyboard leaves very little height on a wide screen, the transcript and
editor sit side by side. Long code
opens from an eight-line preview. **Collapse code** stays within reach at the lower
edge of the visible block. The session state sits above the composer, with
three moving dots during a working turn.

In an empty composer, tap **＋** and choose a picture or file up to 8 MiB
when the host supports uploads. A text draft or selected file changes the
same control to the send arrow. Tap the model name at the left of the composer
to open the current catalog. Choose a model, tap or drag across its supported
effort levels and apply. The setting affects subsequent DeskHelm turns.

Tap the computer name at the bottom of the drawer to open **Paired computers**.
Select **Pair another computer** to add a host, or tap **Switch to this computer** on a
saved host to synchronize its sessions. The app keeps only the selected host connected.
Recent selections and drafts are held in memory by host and session, so
switching back restores them while the app process is alive. Sending and
approval controls wait for synchronization. If delivery could not be
confirmed, the original computer retains the unknown outcome in the app.

The app saves up to 32 profiles and the current selection in encrypted
storage backed by Android Keystore. An upgrade migrates an existing single
pairing as the first and current profile, then removes the old record after
the new record can be read. Pairing again replaces a profile's credential
when its HTTPS origin and certificate fingerprint both match. A fresh QR
for a different fingerprint creates a separate profile. **Forget this computer**
removes that profile and its local state. Use the device management menu in the pairing
terminal to invalidate the device credential on the host.

## Session notifications

Turn on **Settings → Notifications → Session notifications** and allow notifications. The app then keeps its
connection in the background, with one ongoing notification, and tells you when a session
of the connected computer waits for approval, asks a question or ends a turn. Approve once or
reject on the notification. A question opens its session. The lock screen shows the state and
the agent's name only. Some phones restrict background apps and can delay or stop this.
([ADR 0076](../docs/decisions/0076-session-notifications.md))

## Enable new sessions from a paired phone

On a Linux desktop with Kitty and the desired vendor command on `PATH`,
run `deskhelm` for loopback Web, LAN and the configured relay. Enter
`2` for LAN or `3` for public pairing. On either QR screen, `4` shows the
link, `5` manages devices and `6` refreshes the code. Enter `7` on the
overview to add or remove persistent roots by number. Explicit launch
flags override saved roots for one run.

Each authenticated operator on these listeners can browse and launch under
the selected roots. Add `--no-relay` for local use or run `deskhelm pair`
for LAN alone. Use `--launch-project` for one exact directory.

```sh
deskhelm --launch-root work=/home/alex/projects --launch-root labs=/home/alex/labs
```

This opt-in lets paired devices start an available Codex, Claude Code, or
Grok session in an approved project. Keep the selected Bridge running.
In the app, tap **New session**, choose a root and enter a folder. Use **Up**
to go back. Tap **Use this directory**, choose an Agent, then tap
**Create session**. The host opens the session in Kitty and the app waits until
that session appears in the synced list. Send the first prompt when ready.

Managed Claude sessions default to native approvals, not read-only access. Authenticated operators can confirm full access at launch or switch an idle, supported stream-json session between default and full access. Full access extends beyond the selected directory and survives disconnects. Foreground terminals do not offer switching. [ADR 0071](../docs/decisions/0071-claude-thread-access.md)

Codex starts in a read-only sandbox by default. In an authorized directory,
**Access → Full access** starts a new
Codex with `--yolo` after confirmation. Every authenticated operator on those
listeners can launch without sandbox or approvals, even outside the chosen
directory. This does not affect existing sessions. [ADR 0069](../docs/decisions/0069-codex-launch-access.md)
Without a launch catalog, start the Agent from the computer's terminal.

## Connect over ADB

With a USB-connected Android device, leave `deskhelm web --port 8766` running on
the host. In a second terminal run

```sh
adb -d reverse tcp:8766 tcp:8766
```

Open DeskHelm on the phone and paste the connection URL printed by `deskhelm
web`, in the form `http://127.0.0.1:8766/?token=…`. The app permits HTTP only
for `127.0.0.1` and `localhost`. For other hosts, use the equivalent HTTPS
URL with a certificate trusted by Android's system trust store. The app keeps
the token in memory until you disconnect or the app process exits.

The host must keep the session and Web endpoint running. Select a session
in the app to send a prompt, interrupt, or respond to a live request.
The app resynchronizes when it returns to the foreground. Each event and
the retained session view have a 16 MiB mobile limit. Tailscale handoff is
deferred.
