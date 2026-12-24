# Handoff

## Windows tray and Android LAN

Local port on bcf178e. DeskHelm.cmd starts windows.py in the user tray.
windows_sessions.py provides stdio and local thread selection. windows_tray.py
handles native Android pairing, device revocation and optional HKCU startup.
Windows TLS profiles use per-user ACLs. See WINDOWS.md for operation and tests.
Web login, demo approval, native TLS pairing and revocation, 38 adapter tests,
isolated thread resume with history, tray activation and duplicate launch passed.
The Windows picker runs list and attach operations off the UI thread.
The picker and confirmation explain exclusive desktop access and handback.
A busy thread reports its active writer and offers an explicit fork with
goal continuation deferred. Test with isolated threads before live use.
Windows login after reboot and a live model turn remain unverified.

## Upstream handoff

Date: 2026-12-15

Project: DeskHelm

Repository: <https://github.com/cuihuir/deskhelm>

## Current State

[DeskHelm v0.9.2](https://github.com/cuihuir/deskhelm/releases/tag/v0.9.2)
is GitHub Latest at `fd4ff4c` (Android code 9). The signed APK carries the
short list in `android/app/src/main/assets/update-notes.txt`. The first
upgrade from 0.9.1 shows it after installation. Future manual updates
preview it before installation. Unseen notes appear once on first open
and remain available offline in **设置 → 关于 DeskHelm → 本次更新**.

The public 0.9.1 app upgraded itself from GitHub on an Android 15 emulator.
The installed APK matched the signed asset byte for byte, the app ID and
first-install time stayed unchanged, and job 801 was scheduled. Verified all
three lines on first open and no dialog on relaunch. Separate fixtures
verified manual preview, permission, deferral and no repeat after preview.
All 562 tests and Android checks passed. Release lint reported 0 errors and
13 warnings, including the intentional worker-thread write before install.
Verified the release signer, public API, both download routes and a fresh
Linux install with menu reattachment. The owner will update the handset
via OTA. No live service change is needed.

[DeskHelm v0.9.1](https://github.com/cuihuir/deskhelm/releases/tag/v0.9.1)
shipped at `dc4d35c`. Android and Web show the startup order
on **仅发现** rows, with Claude handoff instructions collapsed by default.
The primary hint ships with each client. The HTTP server supplies the optional
Claude handoff. The handset owner confirmed the previous v0.9.0 OTA.

The public 0.9.0 app upgraded itself to 0.9.1 (code 8) on Android 15 after
installation consent. The app ID and install time stayed the same. Verified
the installed bytes, release signer, v2/v3 signatures, alignment, non-debuggable
flag, update job, public API metadata, both asset routes and a fresh Linux
install with menu reattachment. The OTA app showed both short hints and kept
the Claude command collapsed. No handset or live service changes.
All 562 tests and Android pairing and update checks passed. Release lint
reported 0 errors and 12 warnings. All 141 Chrome checks passed on rerun.
The prompt withdrawal check can read the composer before the HTTP reply.
With a 300 ms response delay, the field was initially empty, then restored
the exact text. Use a bounded value assertion if revisiting this test.

[DeskHelm v0.9.0](https://github.com/cuihuir/deskhelm/releases/tag/v0.9.0)
shipped at `92ef2f5`. Both download routes and GitHub's public
update API matched all three staged assets. On Android 15, the public 0.8.0
app fetched 0.9.0 from GitHub and upgraded itself after installation consent.
The installed APK matched the signed asset byte for byte. The app ID and
first-install time were unchanged and job 801 was scheduled. Version code 7,
release signer, v2/v3 signatures, alignment and non-debuggable status verified.
Release lint reported 0 errors and 12 warnings. The public Linux installer
passed a fresh install and menu reattachment with the same Web listener.
All 562 tests, 135 Chrome checks and Android pairing and update checks passed.
No handset installation, workstation service restart or login change.

Android's `TranscriptView` now shows a floating **回到最新消息** arrow when
reading earlier replies. It follows replies again after a tap. Presence rows
say **仅发现** in Android, Web and the dashboard. Android and Web explain why
messages are unavailable. An isolated Android 15 emulator
verified both presence notices, reading position, incoming replies during the
jump, keyboard drafts, expanded code, reduced motion and light/dark themes
with enlarged text.

Bare `deskhelm` now checks both local services before opening or reattaching
the menu. `deskhelm init` and interactive shell installation offer optional
login startup via `deskhelm --background`. Updated CLI, Web and Android hints
and both READMEs. Verified the login unit and ran its command
in an isolated systemd job. The installed launcher passed cold start and
independent recovery of discovery and Bridge with the same Web port.

[DeskHelm v0.8.0](https://github.com/cuihuir/deskhelm/releases/tag/v0.8.0)
shipped at `2539d24`. Both the versioned and Latest links
served the exact installer, APK and checksums. The public GitHub release API
returned all three matching digest, size and URL records. The downloaded
Linux installer worked in a fresh home. Starting and reopening the same
listener, saving a directory and stopping connections preserved the
simulated session. The signed non-debuggable APK (version code 6) passed
alignment and v2/v3 verification and upgraded the public v0.7.0 build on
Android 15 with the same first-install time. Release lint reported 0 errors
and 11 warnings. Upgrade to this build manually once to enable the updater.

Android checks GitHub for newer releases and uses PackageInstaller for verified
same-signer upgrades. On Android 15 a local feed and two same-signer
fixtures exercised the first authorization and automatic in-place update.
Bad digests and different signers were rejected. Disabling automatic
updates removed the scheduled job.

The connection service now supports reopening `deskhelm serve`, saved working directories
and reuse of an available LAN address. Android and Web handle Claude Code
`AskUserQuestion` groups with single choice, multiple choice and written
answers. See [ADR 0062](docs/decisions/0062-reattachable-serve.md) and
[ADR 0063](docs/decisions/0063-claude-operator-questions.md).

All 555 tests, 133 Chrome checks and Android pairing checks passed during
development. With Claude Code 2.1.312 and a local scripted Messages endpoint,
the Android 15 emulator answered the native dialog and Chrome answered
stream-json. Each produced one tool result. The native dialog accepted an
answer after 23 seconds on the same ticket. Reopening and stopping the menu
preserved running agents. Existing Claude processes require a fresh managed
launch to enable question cards.

[DeskHelm v0.7.0](https://github.com/cuihuir/deskhelm/releases/tag/v0.7.0)
was published at `10ccefd`. The versioned and Latest downloads of
`install.sh`, `DeskHelm.apk` and `SHA256SUMS` matched the staged files. The
public installer succeeded twice in a clean Linux home. The installed
`serve` command displayed a simulated session and browsed two directory
levels. Closing it left the test Bridge and session running.

DeskHelm 0.7.0 (2026-12-14) adds **新建会话** on Android and Web.
Run `deskhelm serve --launch-root work="$HOME/project"` with Kitty and
an installed Agent to grant authenticated operators on loopback Web, LAN
and the configured public relay access to browse this directory tree and
start a session. Use `--no-relay` for local use. Without any grants, launch
is disabled. Standalone listeners can grant different directories. See
[ADR 0061](docs/decisions/0061-operator-directory-browser.md).

The connection terminal remembers the LAN choice. Each action has its own
row. In `serve`, 1 opens Web, 2 LAN pairing and 3 public pairing. On the QR
screen use 4 for the link, 5 for device management and 6 or Enter for a
new code. Kitty renders the QR at one quarter of its previous area.
Expired codes show 已过期 in white on dark gray until manually refreshed.

All 544 no-hardware tests, 127 Chrome checks and Android pairing checks
passed. Android release lint reported 0 errors and 11 warnings. The signed
APK (0.7.0, code 5) passed alignment, v2/v3 and release certificate checks.
An Android 15 emulator upgraded from the v0.6.1 release asset (0.6.0,
code 4), retained the app ID and first-install time and launched the new
APK. Nested directory launches used a scripted Agent and a real session
host. No paid model turn was needed. The three listeners were checked
together, with existing sessions preserved.

DeskHelm 0.6.1 (2026-12-10) ships three Linux-side fixes after v0.6.0. The
Android app is unchanged and keeps version code 4 / 0.6.0. The release attaches
v0.6.0's signed `DeskHelm.apk` byte for byte so the README's latest-download
link keeps working, and its notes say that the app is unchanged.
[v0.6.1 is published as Latest](https://github.com/cuihuir/deskhelm/releases/tag/v0.6.1)
at `4e310c3`, with bilingual notes.

- The Bridge no longer counts a subscription's replay against its 512-frame
  outbound queue. With six sessions the replay reached 599 events, so the
  Bridge closed every new Web and Android subscription before it finished, and
  `deskhelm web` reported the Bridge unavailable while sessions kept working.
  The user's Bridge restarted with this fix; hosts, the web page and the link
  reconnected.
- A foreground Claude approval stays open while the terminal dialog waits, up
  to 30 minutes, instead of expiring after 25 seconds while the terminal still
  asked. A card answered in the terminal still closes only when its tool ends.
- The visible text of a Claude thinking block is shown with the replies.
  Through the Magpie gateway, the agent's notes between tool calls arrive as
  such blocks, so Android and Web showed only tool rows between replies.
  [ADR 0060](docs/decisions/0060-claude-open-approvals-and-visible-thinking.md)

The last two take effect in a Claude terminal only after it restarts; the
user's terminals still run the earlier host and mod, and the user restarts
them when convenient. The user's Bridge already runs the first fix. The user
chose not to restart any session for this release.

DeskHelm 0.6.0 (Android version code 4) lets Android and Web send while an
agent works. The Bridge queues a prompt until the turn ends, at most eight per
session in memory, and sends them one turn at a time under their own command
ids. A prompt that a host refuses because its vendor is still busy waits
again with bounded backoff. **立即发送** (send now) adds a prompt to the
running turn on Codex (`turn/steer`) and on foreground Claude. For Claude, the
mod appends the prompt as a user row after the next tool batch and shows a
toast, or sends it as the next turn. Waiting prompts can be sent now or
withdrawn from the composer. The capability `steer` replaces
`prompt_while_busy`, so every process and the Android app must be upgraded
together. [ADR 0059](docs/decisions/0059-queued-prompts-and-send-now.md)
[v0.6.0 is published as Latest](https://github.com/cuihuir/deskhelm/releases/tag/v0.6.0)
at `46994ba`, signed with the v0.4.0 and v0.5.0 identity. On 2026-12-10 the
0.6.0 debug APK was installed on the Xiaomi over USB adb (version code 4, the
same debug signer, pairings kept). The user's Bridge, discovery and
`deskhelm link` then restarted with 0.6.0, and the link again runs from
`deskhelm relay` in its kitty window. At the user's request, their foreground
Claude terminals were not restarted. Their older hosts reconnected: prompts to
those sessions queue, but send now appears only after each terminal is
restarted by hand. NovaSlicer was working and reconnected under a new Bridge
key. The phone test session in `tmux -L deskhelm-test` on
`/tmp/deskhelm-queue-test` exited at 10:09 on 2026-12-10; remove its directory
and tmux server when they are no longer wanted.

DeskHelm v0.5.0 (Android version code 3) released the two Claude changes
below with the v0.4.0 installer layout and Android signing identity.
[v0.5.0 is published as Latest](https://github.com/cuihuir/deskhelm/releases/tag/v0.5.0)
at `6998665`. Its APK signer matches v0.4.0's, so it upgrades that release
in place. The development Xiaomi keeps its debug build.

Android and Web follow a running turn of the
foreground Claude route. The session mod forwards each stored main-loop
text block, tool use and tool result, and the host publishes them as
messages and tools. The `turn.complete` answer is published only when its
block did not arrive. A refusal that DeskHelm delivered is declined; a
terminal refusal shows as failed, because Claude reports both alike. Each
`claude` launch stages the mod again, so terminals started earlier change
only after they restart. [ADR 0057](docs/decisions/0057-claude-native-terminal-bridge.md)

Android and Web can also switch a foreground Claude session's model and
reasoning effort while it is idle and interrupt a running turn. The mod
declares these controls and publishes a catalog of the `/config` model
choices. A change goes through the `/config` model row and `/effort`, so
Claude also saves it for new sessions, as the terminal commands do. Both
surfaces say so from the catalog's `settings_scope`. A session started with
`CLAUDE_CODE_EFFORT_LEVEL` offers model choices only. Web now names only the
settings a session declares. On 2026-12-09 the user installed the debug APK
on the Xiaomi from a Wormhole link, `deskhelm link` was restarted with this
checkout, and the foreground Claude terminals were resumed in their kitty
tabs so they load the new mod. The user's `~/.claude/settings.json` sets
`CLAUDE_CODE_EFFORT_LEVEL=max`, so those sessions offer model choices only.
[ADR 0058](docs/decisions/0058-claude-operator-settings-and-interrupt.md)

DeskHelm v0.4.0 is the first release packaged with the Linux installer and
the signed native Android app (`io.deskhelm.android`, version code 2). The
release contains native Codex and Claude terminal integration, Android/Web
session control, LAN pairing and a self-hosted public relay. The installer
is pinned to the tagged commit. The signing identity is stored outside Git
and its passwords are held in the project keyring. Public downloads and the
one-command setup are listed in the [README](README.md#install-on-linux).

The [English](README.md) and [Chinese](README.zh-CN.md) project pages show the
same scripted conversation in a release Web build and on an Android handset.
The localized “How a session travels” figures follow one tool permission from
request to decision to result. Both SVGs share the [editable diagram](docs/architecture/session-travel.html).
GitHub-rendered Markdown was checked at desktop and phone widths in light and
dark themes, including image selection, text fit and internal link targets.

[v0.4.0 is published as Latest](https://github.com/cuihuir/deskhelm/releases/tag/v0.4.0)
at `b22e48a`. The three public assets matched the staged SHA-256 hashes.
From an empty Linux home, the public one-line installer bootstrapped uv,
installed 0.4.0, ran a second time, and exposed a simulated session through
the installed Bridge. All 495 regression tests passed. Android release lint
reported no errors and 11 warnings. The signed APK passed alignment and
v2/v3 signature verification. The paired development phone stayed on its
existing installation.

Bare `deskhelm agent claude` from a foreground Linux terminal now opens Claude's
native TUI and can start the Bridge without shell integration. Noninteractive
launches and the explicit stream-json handoff retain their existing entry
points. The earlier interactive command started a stream-json writer. Resuming
its UUID in another terminal opened a second live writer with a separate
conversation view. The integrated launcher checks named UUID reservations,
and remote prompt and approval dispatch checks for a confirmed competing
process. A conflict pauses the affected binding and leaves both processes under
the user's control. [ADR 0057](docs/decisions/0057-claude-native-terminal-bridge.md)

The reported split session was recovered in its original project. Both target
writers exited, native resume opened the original UUID once, and its original
event IDs were preserved. Through the existing public relay, the Xiaomi and
the native TUI each displayed the user text and assistant reply for three
alternating turns in that same process. Each test prompt appeared once in
Claude's native history. The repaired conversation is open on both devices.
Independent cold-start Chrome tests with an isolated Messages fixture also
verified competing raw and managed resumes, rejection before another model
request, and recovery after the writers exit. A fresh integrated shell refused
a duplicate explicit resume even when only the Bridge was running. All 495
no-hardware regression tests passed with the documented voice/runtime command.

Start `deskhelm`, open an integrated Bash or Zsh terminal and run
`claude` in the project. The paired Android app and Web can send idle text to
that foreground Claude Code process and answer supported one-time permissions.
`deskhelm shell-init --install zsh` or `bash` enables new terminals. The
launcher loads a mod only for that invocation. The foreground adapter lives
in `adapters/claude/deskhelm_claude_adapter/live_{launch,host,transport}.py`
and `live_mod/`. It issues a fresh Bridge key for each confirmed native
selection and waits for work on a private socket. Slash commands, interactive
questions and attachments use the original TUI; model, effort and interrupt
also work from Android and Web. Independently started terminals stay in the
read-only group. [ADR 0057](docs/decisions/0057-claude-native-terminal-bridge.md)

The installed Xiaomi app used its existing public VPS pairing and the real
Claude provider with Claude Code 2.1.312. A keyboard prompt, an Android
prompt and a keyboard follow-up recalled random markers in both directions.
The foreground PID and native UUID stayed the same, and the native history
recorded the phone submission once. A second run after native `claude --resume`
repeated the round trip with fresh markers on the final packaged mod code.
The provider reported `claude/claude-opus-5-5`. USB drove the phone controls
and the ADB reverse list was empty. A separate run used a local Messages
fixture and the same public pairing to verify Android approval. The phone
showed the exact Bash command. One approval appended one line to the test
file and both the terminal and phone showed the reply.

Independent Chrome acceptance used a real native terminal and an isolated
Messages fixture. It covered two same-directory sessions, Web and keyboard
Bash approval races, `/clear`, native resume, and Bridge restart. Each approved
command ran once. Opening and reloading Web, using the resume picker, or
reconnecting the Bridge caused zero model calls. The wheel contains the mod
manifest and hook sources. All 486 Python tests passed, including the Claude
launch and live-host regressions.

For an independently started terminal, the optional manual handoff remains
available. Copy `deskhelm agent claude resume <UUID>` from its presence row,
exit native Claude and run the command in the original project. After that
host exits, native `claude --resume <UUID>` can continue. The earlier Xiaomi
and Web trials verified that sequence with the same native history.
[ADR 0056](docs/decisions/0056-claude-native-session-handoff.md)

The [product direction](docs/product/README.md) and [core architecture](docs/architecture/native-session-control.md)
follow a native session from terminal launch through one remote approval to native resume.
The architecture separates vendor history, live host bindings, Bridge state and client drafts.
Web, LAN and relay listeners share the fold but have independent connections and revisions.
Presence, live control and native history continuity require separate evidence per vendor.
Codex and Claude Code are the first-party targets. Pi, a read-only inbox, an addressed
group bot and workstation controls illustrate the extension design. The founder's
Paseo and herdr trial notes are scoped to the workflows tested, with Ovis linked
for current mobile support. The repeated file checks in Paseo have no confirmed
cause. Passive observation must create zero model turns.

The README quick start passed with `uv sync --locked` in a fresh public v0.3.0
clone. Chrome signed into the isolated scripted session, approved its
`echo demo` request and received the completed reply. The Markdown tables and
Mermaid graph rendered. The documentation links, both incoming README heading
links, upstream links and development CLI help were checked. That release
carried source only.
The architecture figure uses the selected gray/orange diagram-design palette.
Its offline/accessibility and connector-geometry checks pass. Chrome rendered
it at 1280px and 392px with horizontal scrolling confined to the figure.
The skill was installed in the user Codex skills directory from upstream
revision `8a6398c954b61fd98e0a7cfbd4f384ec10e1b7d6`.
[ADR 0055](docs/decisions/0055-shared-operator-actions.md) proposes an additive
HTTP operator action projection. It is not implemented. The next engineering
step is to capture the Codex round trip as one acceptance case, then exercise
the proposed projection with Web and native Android using identical fixtures.

The native Android build includes a compact conversation header, composer
activity indicator, bottom-pinned code folding, a model picker with segmented
effort controls and an add/send slot that also sends file-only drafts.
Settings contains Appearance (system, light, dark) and About. The device-local
appearance choice applies to the operator and scanner. The Xiaomi device
exposed competing add/send buttons, an oversized Settings divider, and a
docked landscape keyboard that left only two pixels for messages. The revised
native layout has a shared editor surface, grouped assistant replies, and a
side-by-side conversation and editor in very shallow landscape windows.
Final landscape-IME verification and installation of this build in the daily
app remain pending. QA was paused to preserve an unconfirmed device draft.
The focused
Codex model-reporting changes passed all 89 adapter, host and proxy tests.

Codex terminal integration (ADR 0054) is implemented on `next`. Use
`deskhelm shell-init --install zsh` or `bash`, open a new terminal and run
`deskhelm`. Interactive `codex`, `-m/--model`, explicit `--yolo` and
startup `resume` use the native TUI's RPC connection. Admission uses the
installed CLI's remote options and actual session evidence. An unavailable
version label is recorded as unknown. An early shell launch failure hands
the original arguments back after private host cleanup.
All 454 no-hardware tests passed, including unlisted and missing version
labels, native fallback with the original arguments, and a TUI exit without
relaunch. Real CLI builds 0.151.0 and 0.173.0 accepted the remote TUI options
and completed an isolated Unix app-server `initialize` handshake. These
checks opened no threads and requested no model turns. For 0.151.0 the live
evidence ends at that handshake.
Real Codex 0.173.0 and Zsh with a local Responses provider verified model
selection and same-project resume by picker, UUID and `--last`. Web input
continued the original UUID and context on `gpt-6-luna`, overriding the
fixture's different model default. Opening or cancelling the picker made no
provider request. A bounded handoff lets the conversation take over when its
connection overlaps the closing startup picker. Selecting a different worktree
via `--all` restored the original UUID and saved cwd in native Codex; its
private host closed. All 446 Python tests passed. Android was not attached.
Initial prompts and other unsupported combinations go to the vendor binary.
Each launch has its own private sockets and inherits the actual terminal.
Independently launched Codex main TUIs are now discovered from Linux foreground
terminal and process metadata, including parameterized launches before a first
turn. A read-only row has a stable terminal-scoped ID. Under native passthrough,
independent Zsh PTYs with `-m` and `--no-daemon --sandbox read-only` appeared together in
the Web projection; exiting one removed only its row. A concurrent routed
`--yolo` appeared once as interactive. Plain and full-access launches were
verified separately in real Codex 0.173.0. An explicit Web submit reached the
yolo test TUI and the recorded turn used full access, approval policy never
and `gpt-6-luna` against a local fixture provider. The live workstation
discovery process was refreshed and the authenticated Web snapshot contained
one read-only `klipper_screens` row at that time. In a separate check of explicit `deskhelm codex --yolo`,
the native TUI showed full access but a Web binding was not observed within
20 seconds. The successful bidirectional test above used shell-routed
`codex --yolo`.

Isolated Bash and Zsh PTYs running Codex 0.173.0 exposed distinct writable
targets for two ordinary terminals in the same directory, with zero turns
from startup or observation. Web-to-TUI and TUI-to-Web replies appeared in
one native thread and two recorded `gpt-6-luna` turns. The other terminal
stayed untouched. Web accepted a one-time approval and cleared the ticket;
the command exit code was not captured. With Codex's own `/resume` picker,
both `current` and `session` cwd preferences restored the selected native UUID
and project under a fresh Web key. Both the turn count and the loopback test
provider's request count stayed unchanged during the switch. An attempt to
resume a different project's UUID preserved its saved directory and opened
no new target. An untrusted test project required Codex's trust confirmation
before Web had an actionable target. Normal quit returned to the shell;
`deskhelm stop` returned new launches to the vendor daemon. The authenticated Web operator was used;
this run did not repeat physical Android or VPS checks. The complete Python
suite passed all 431 tests with the workspace checks enabled.

The Android conversation now displays live activity, disconnection and the
last outcome, and reads the host's pushed catalog for model/effort choices.
Web and Android can submit one file or photo up to 8 MiB (ADR 0053).
The source, debug APK and local launcher include the change. Running old
Bridge, host and HTTP processes must be relaunched to advertise it.
An isolated real Codex 0.173.0 session identified an uploaded PNG and read
the unpredictable contents of a text attachment through the Web HTTP API.
The native rollout recorded exactly two turns, both `gpt-6-luna`, low effort.
Claude/Grok upload paths have driver fixture coverage. All 415 Python tests
passed together, and the Chrome fixture passed 106 checks. On the Xiaomi,
an isolated QA app and scripted session verified idle, working, failure
details, offline, model/effort changes and restoration of the agent defaults.
The check caught a missing `configure_session` in the Android command list;
the fix was verified on the phone. A test picker supplied content URIs for
text and PNG fixtures, and the host received their exact bytes. The system
document picker and VPS upload were not exercised in this run. The fixed
debug APK is installed and hash-matched on the Xiaomi (SHA-256 prefix
`472b891fe193`), with zero lint errors and eight warnings. The QA package,
its data and the USB reverse mapping were removed.

The terminal / shared mobile operator milestone was implemented through
T08 during development for v0.4.0. The native Android operator passed T09a on a USB-connected
Pixel XL. T09c passed on the same phone over actual Wi-Fi with a terminal
QR and a dedicated simulated Bridge session. The earlier wireless ADB
check covered mobile Chrome. The Pixel XL has since used the persistent VPS
relay to continue a real Codex thread, approve a command and create a second
session. T09b (Tailscale Wi-Fi to cellular) is deferred.

| Component | Where | State |
|---|---|---|
| Bridge | `bridge/deskhelm_core` | Single-threaded actor at `bridge.sock`; hosts start it on demand |
| Codex host | `adapters/codex`, `deskhelm codex` | Managed TUI and approval proxy. Direct native-ID startup resume verified on 0.172.0 and 0.173.0 |
| Claude and Grok hosts | `adapters/claude`, `adapters/acp`, `deskhelm agent` | Live-checked with Claude Code 2.1.312 and Grok 1.0.60 |
| Surfaces | `deskhelm_client`, `deskhelm_web`, `deskhelm_dashboard` | Responsive web page, terminal dashboard and settings, default port 8766 |
| Voice host | `bridge/deskhelm_voice_host`, `deskhelm voice` | Paraformer ASR, Piper, Kokoro, or IndexTTS notices, right-Alt PTT; user-verified in 0.1.0 |
| Demo | `deskhelm simulate` | Fake session host with a scripted turn and approval |

What each release added:

- **0.1.0:** protocol v2, with a single-threaded Bridge, one session host per
  agent, and the page, dashboard, and voice surfaces (ADR 0043).
- **0.2.0:** the web page rebuilt on a server-built transcript (ADR 0044);
  tool outcomes and approvals that show what they would allow (ADR 0045);
  driver fixes for Claude, Grok, and Codex; and a README with a screenshot,
  a flowchart, and a quick start.
- **0.3.0:** answering agent questions on the page (ADR 0046), after the user
  saw a Codex question as a plain list and its TUI answer as raw
  `<send_user_message_question_reply>` JSON. An input request carries its
  questions and options as operator-only content; a non-blocking request
  outlives its turn; an operator-only `answer` command answers by question
  id; `input_resolved` says how a question ended and with which answers.
  Codex 0.166.0's `request_user_input_async` questions (an `agentMessage`
  with `questions`, which Codex does not wait on) and `requestUserInput`
  requests become answerable cards. DeskHelm answers an async question with
  the TUI's own reply message, recognizes the TUI's answers, and never shows
  the wrapper. The card offers the options (the first chosen, as in the
  TUI), a free-text answer, and one submit, and keeps a half-typed answer
  while the agent works.

`voice/runtime` installs the checkout as an editable path dependency, so no
command, test, or tool needs `PYTHONPATH`. The two uv projects stay separate
so model dependencies never enter the root package.

## Android operator

The native Android app opens on the conversation. Drag horizontally or tap
the menu for the session drawer. Its footer selects the paired computer;
New opens a project and vendor offered by that computer (ADR 0051).
The Keystore-protected store migrates the previous single pairing. Choices,
drafts and pending commands are scoped to the local pairing and connection.
The Pixel XL retained its paired connection over an APK upgrade. A public
Codex host and a separate LAN fixture on the same workstation advertised
identical Bridge keys; each retained its own draft across two switches.

An independent worktree on `ui/android-motion` delivered the UI change in
`f38f4f1`. Its Android source changes were integrated into the main working
tree. On Pixel XL, the drawer followed a slow drag, settled on release,
cancelled a short drag, closed on Android Back and opened the host selector.
The 5.6-second screen recording covers the initial drawer. The follow-up
in `8c1a45d` and the integrated `DrawerLayout.java` also support
rightward drag-back on secondary screens. On the Android 10 Pixel XL, an
intermediate frame showed the original drawer behind Settings. Short and
opposite drags stayed in Settings. Long and left-edge drags, the toolbar
arrow and Android Back returned to the open drawer. Pair returned to
Computers, and New returned to its actual conversation or drawer entry.
All four corners of the drawer matched its fill across the full app height.
The integrated debug APK was built and installed; lint reported zero errors
and seven warnings. Android 14 predictive Back and TalkBack remain untested.
See the [design](docs/product/android-operator-ux.md) and
[Android guide](android/README.md).

ADR 0048 delivers the mobile operator as an installed native app in
`android/`. Its platform views consume the Web host's authenticated
session events. Android accepts system-trusted HTTPS and explicit loopback
HTTP for ADB. Manually entered Web links live in process memory. ADR 0049
adds a separate pinned HTTPS listener and a Keystore-encrypted pairing
that survives Android process restart.

On a USB-connected Pixel XL (Android 10), the debug APK submitted a
prompt, then approved `/usr/bin/true` on Codex 0.172.0. The command exited
0. On the native CLI, the same vendor ID retained the word `juniper` and
recalled the approved command. A scripted host separately verified native
questions, drafts across rotation/background, and a missing receipt across
foreground reconnect with one dispatch. Identical text from a different
command left the unknown notice in place; the late matching command ID
cleared it. ADB was the transport in that Codex check.

For T09c, the phone camera scanned a real Kitty terminal QR. The phone
reached the dedicated listener over wlan0 with no ADB reverse mapping.
A simulated prompt received a reply, cold start restored the same host and
pending approval, and tapping Approve completed that turn. Revoking the
live device disconnected the app. An incorrect pin failed the handshake
with zero HTTP bytes received at the test peer. Forgetting cleared the
local record. The isolated test pairing was retired. For normal use keep
`deskhelm pair` and the desired session host running.
Build/install steps are in [android/README.md](android/README.md).
A native event or retained projection is limited to 16 MiB.

## Public relay

ADR 0050, `deskhelm link`, the native v2 invitation and
[gateway deployment](deploy/relay/README.md) implement T10–T13. One
explicitly provisioned workstation key can publish one allocated TCP port.
The workstation verifies the gateway key. The phone verifies the workstation
TLS 1.3 certificate and uses a per-device credential inside the tunnel.
The same gateway can be project-operated or self-hosted.

The debug APK on an Android 10 Pixel XL used the v2 **paste** entry on Wi-Fi
to reach a temporary Debian VPS, with no ADB reverse mapping. It sent a
prompt to a private simulator, recovered its pending approval across an app
force-stop, approved it and received a reply. Revoking the live phone
returned it to pairing. The separate API probe verified rejection, duplicate
enrollment refusal, anonymous denial, tunnel recovery after a gateway restart,
and live stream revocation. Android's actual pairing classes on a desktop JVM
also refused the wrong pin before the original code was used successfully;
the USB device disconnected during that negative check. The public field run
did not include optical scanning, cellular handoff or a live vendor turn.

The temporary unit, keys, listeners and local enrollments from this first
simulation run were retired. The subsequent real-device and interrupted
receipt checks are recorded below.

## Current field acceptance

The user approved keeping the gateway on the VPS. Its independent
`deskhelm-relay.service` is active and enabled at boot. The existing SSH,
frps and sing-box services remained active. For regular use the workstation
operator runs `deskhelm relay` in a terminal to start the saved
`~/.config/deskhelm/relay/connect` launcher and show the QR. Local
keys and deployment addresses are outside Git. A primary-workstation
pairing is separate from the temporary acceptance Bridge. A permanently
running workstation link was not requested.

The replacement Android handset (24129PN74C) paired through the regular
VPS route and the operator confirmed the session list appeared. The
workstation had a live link connection and the phone had no ADB reverse
mapping. This check covered pairing and reading sessions.

P0: the Pixel XL scanned a refreshed v2 invitation, sent a prompt to a real
Codex thread over public Wi-Fi, and approved a single harmless command that
exited 0. A first unanswered ticket exposed an incorrect native-resolution
label; expiry now carries its own reason and the original native request
remains answerable. A gated simulator cut the actual SSH tunnel after prompt
and approval delivery but before the HTTP receipt on two separate runs of
the operation. Each effect reached the driver once. The CLI reconnected and
served a fresh snapshot. The native terminal resumed the same vendor ID,
recalling both the desktop and phone markers.

P1: the Pixel selected a host-offered project, created a real Codex 0.173.0
session with no prompt and sent its first message after the actual ready key
arrived. Web API and Android test turns used `gpt-6-luna`, verified from
their native turn records. Earlier 0.172.0 acceptance turns used the prior
model. CLI 0.173.0 was kept at the user's request. No cellular handoff was
attempted. The temporary local and remote fixtures and the phone's two
acceptance pairings were retired.

T18/T19: `deskhelm codex resume <native-thread-uuid>` delegates the selection
to the native TUI. On 0.172.0 and 0.173.0, a real Kitty session restored the
specified UUID with matching directory and permissions and zero model turns.
A missing UUID, wrong directory or incompatible policy opened no operator
session. The subsequent Claude Code 2.1.312 round trip and scoped hook
validation are recorded in T15. The Grok ACP round trip remains open in
[the roadmap](docs/architecture/mobile-native-sessions.md).

Bare `deskhelm` now starts or reuses the local Bridge and one detached
discovery service; `deskhelm stop` stops discovery. ADR 0052 covers the
presence-only handshake and leases. Vendor discovery modules live under the
three adapters. Web, Android and the TUI show observed identities with their
own read-only state. Remote input uses a managed host. The regular workstation
now runs the upgraded Bridge and discovery service. The existing managed host
re-registered after the upgrade. The Pixel XL received the matching debug APK
over authorized USB; the installed APK checksum matched the local build.
On 2026-12-03 the USB-connected Xiaomi 24129PN74C also received the rich-reply
debug APK via an in-place install. Its installed APK SHA-256 matched the build.

Web and Android now keep discovered native sessions in a counted, initially
collapsed group below managed sessions. Activating a presence row displays
the DeskHelm launch requirement in the list and preserves the current
selection and draft. A host with only observed sessions opens with no
conversation selected. All 82 desktop/mobile Chrome checks passed. The
debug APK built, lint reported 0 errors and 7 warnings, and the installed
APK checksum matched on the Pixel XL. On that phone, temporary instrumentation
fed synthetic session snapshots to the installed activity and exercised
expansion, the tap explanation, draft retention, a live list refresh, the
observed-only empty state and collapse on host switch. The test package was
removed. A running desktop Web process caches assets until restarted;
refresh the browser after restarting `deskhelm web`.

Both operators can preview linked Markdown images in completed agent replies.
A tap fetches a bounded HTTPS PNG, JPEG or WebP directly on the client.
Web requires CORS. The Bridge and relay still exchange the text projection.
Android formats completed replies with native spans and views, including
compact tables, and streams plain text until completion. Settings now holds
only About and the installed version, and appearance follows Android.
All 96 Chrome checks and 45 targeted host/projection regression tests passed.
The debug APK built and passed lint with eight warnings. On the USB Pixel XL
the installed APK checksum matched. Native instrumentation using a synthetic
reply and a controlled image response verified stream-to-rich formatting,
zero automatic image fetches, one tap producing a decoded PNG and the About
page. The temporary instrumentation package was removed.

The regular VPS endpoint showed five Claude presence leases and the Bridge
restart notice. An already subscribed client then saw a newly started simulator,
received its dispatch receipt and streamed the full reply on the same connection.
The test pairing was revoked and the simulator stopped. The operator separately
confirmed that a DeskHelm-launched session works from their phone. Phone-side
session creation is disabled on this public link; launch on the workstation.

The working tree includes the Linux installer and tag-pinned release asset
generator. `bash install.sh` succeeded on this workstation. Isolated installs
covered first install, repeat install, recovery from a failed upgrade, and a
Bridge with a simulated session. The Android QR reader decoded the Segno
fallback for LAN and relay invitations. v0.3.0 preceded the installer and
APK assets. See [release steps](docs/software/releases.md).

Claude Code 2.1.312 and Grok 1.0.60 each passed 2 → 1 → 0 with ordinary
same-project terminals and no prompts. Claude's managed stream was excluded;
Grok rejected a stale native registry row after a crash. The discovery Android
debug APK and lint passed (zero errors, seven warnings). Browser and dashboard
checks covered read-only rows beside managed sessions.

With discovery running first, two real Codex 0.173.0 terminals (shared
daemon and embedded) in one project appeared under the same two native
UUIDs in authenticated Web, an independent BridgeClient and the CLI.
Closing one removed only its row. Stopping discovery preserved the other
terminal, and restarting rediscovered its original UUID. Discovery checks
vendor TUI writer evidence before initializing the daemon connection;
Codex retained its own originator. No prompts or interaction events were
produced. Final no-hardware regression: 407 tests passed.

## Mobile milestone

- The [design and field record](docs/architecture/mobile-native-sessions.md#本轮验收记录--2026-12-02)
  covers T01–T08 and the native Android field records for T09a and T09c.
- ADR 0047, `adapters/codex/` and `deskhelm_host/link.py` fence each
  confirmed native selection. A new selection receives a fresh Bridge key.
  The same live host reuses its key when the Bridge restarts. On Codex
  0.172.0 a remote resume checks the saved permissions and workspace.
  Another native writer can temporarily leave the TUI showing read-only
  history. Use its retry after the writer releases the thread.
- `deskhelm settings [--socket PATH]` writes the next web launch port for
  that Bridge. The [Kitty mappings](bridge/README.md#terminal-settings-and-shortcuts)
  open dashboard and settings in separate tabs. They were exercised with
  synthesized key events on the real Kitty dispatcher and an isolated config.
- `deskhelm_client/connection.py` and protocol v2 wait for the final
  subscription replay before enabling controls. The web store settles
  prompts by command ID and preserves unknown outcomes without retry.
  Drafts and receipt state can survive a gap for up to 64 removed sessions;
  the page holds at most 16 optimistic prompts per session.
- Passive-observation regression: one authorized fixture write, one external
  edit, replayed tool events and several clients produced zero extra
  submits/turns and preserved the external edit and fixture configuration.
  Group-chat plugins remain a future opt-in feature.

## Key Decisions

- ADR 0043 with D1 to D4 accepted as recommended: a bounded in-memory
  interaction window, exact voice phrases only for a single answerable
  approval, and removal of every v1 path.
- ADR 0045: the Bridge, hosts, and surfaces of one release run together, and
  no component checks the release of its peer. Breaking changes are preferred
  over compatibility layers while DeskHelm has no users.
- A request's detail, an input request's questions and answers, and a tool's
  command line are content: only the operator's interaction stream carries
  them, and console tickets stay content-free for the voice and device tiers.
- ADR 0046: only the operator tier answers questions, by question id. A Codex
  async question is answered with the TUI's own reply message, so the TUI
  takes it off its queue.
- The page has no build step, framework, or dependency; transcript logic and
  wording live in `deskhelm_client`, so the page and the dashboard agree.
- ADR 0059: the Bridge owns the prompt queue, so every surface and the voice
  tier share it. It sends a queued prompt again only when the host proved
  nothing reached the vendor. Send now is the `steer` capability, not a
  second queue.
- Superseded ADRs keep their text; their status lines name what changed.
- uv uses the official PyPI index; the Tsinghua mirror was removed from the
  user's shell configuration at their request.

## Validation

- v0.6.1 release: all 533 no-hardware tests and 122 Chrome page checks passed
  on the release commit. Nothing under `android/` changed since v0.6.0, so no
  APK was built: v0.6.0's published `DeskHelm.apk` matched its `SHA256SUMS`,
  signer `869ca359…f83a`, version 4 / 0.6.0 and debuggable false, and was
  attached unchanged. The public assets matched `SHA256SUMS`, and the latest
  APK link served the v0.6.0 file. From an empty Linux home, the public
  installer installed 0.6.1 and ran a second time; its Bridge served a
  simulated session to an interaction subscriber and took a prompt.

- 2026-12-10 fixes after v0.6.0: all 533 no-hardware tests passed in the
  voice-runtime environment, including two server tests (a 30-event replay
  through a 4-frame live queue, and live frames past the bound still closing
  the connection) and two Claude host tests (repeated exchanges, a request
  the mod stopped asking about, and the limit). The new replay test failed
  against the previous `server.py`. The mod passed the Node syntax check. An
  isolated Claude Code 2.1.312 with a scripted fixture showed thinking text
  before and after a tool as assistant messages, approved a request held for
  50 seconds from the operator, and closed a card answered in the terminal as
  native when its command ended 12 seconds later.

- 2026-12-10, on the phone: the user tried queued prompts and send now from
  the 0.6.0 debug app on the Claude test session and reported that they
  worked. The user declined a live Codex check. The phone's debug build and
  the workstation run the v0.6.0 sources; only Handoff.md changed since the
  tag.

- v0.6.0 release: all 529 no-hardware tests passed on the release commit.
  Android release lint reported no errors and 12 warnings. The signed APK
  passed alignment and v2/v3 verification with signer SHA-256
  `869ca359…f83a`, application ID `io.deskhelm.android`, debuggable false
  and version 4 / 0.6.0. The public assets matched `SHA256SUMS`. From an
  empty Linux home, the public installer installed 0.6.0 and ran a second
  time. With its Bridge and a simulated session, a prompt during a turn was
  queued and then delivered, and one sent now joined the turn.

- 0.6.0 queued prompts and send now: all 529 no-hardware tests passed in the
  voice-runtime environment, and all 122 Chrome page checks passed, including
  queueing, send now, withdrawal and a prompt waiting for an approval. Every
  page and mod module passed the Node module syntax check. The debug APK built
  with a temporary Temurin 21, Android lint reported no errors, and the
  pairing contract checks passed. `deskhelm agent claude` with Claude Code
  2.1.312, a private Bridge and a scripted Messages fixture ran twice: during
  a turn a prompt was queued, one sent now reached the next request after its
  tool result, a toast named it, and a withdrawn one reached no request. The
  queued prompt started the next turn under its own command id.

- v0.5.0 release: all 504 no-hardware tests and 113 Chrome page checks
  passed on the release commit. Android release lint reported no errors and
  12 warnings. The signed APK passed alignment and v2/v3 verification with
  signer SHA-256 `869ca359…f83a`, application ID `io.deskhelm.android`,
  debuggable false and version 3 / 0.5.0. The public assets matched
  `SHA256SUMS`. From an empty Linux home, the public installer installed
  0.5.0, ran a second time, and its Bridge served a simulated session.

- 2026-12-08 Claude operator settings and interrupt: all 504 no-hardware
  tests passed in the voice-runtime environment, including five new live-host
  tests. The Chrome page check passed, and every page and mod module passed
  the Node module syntax check. The esprima check already fails at HEAD on
  four modules that use syntax newer than ES2017. `deskhelm agent claude` with
  Claude Code 2.1.312, a private Bridge and a scripted Messages fixture
  switched model and effort from the operator, restored the default, followed
  terminal `/model` and `/effort`, interrupted a turn and refused a change
  during a turn. A `CLAUDE_CODE_EFFORT_LEVEL=high` session offered only
  models. Chrome drove the Web menu against both. The debug APK built with a
  temporary Temurin 21; it was not installed because the phone was
  disconnected.

- 2026-12-08 foreground Claude turn progress: all 499 no-hardware tests
  passed in the voice-runtime environment, including four new live-host
  tests. `deskhelm agent claude` with Claude Code 2.1.312, a private Bridge
  and a scripted Messages fixture published reply blocks and tool phases
  for Bash, Read, a failed read, remote approval and rejection, thinking,
  an API error and an interrupt. The paired Xiaomi, through the public
  relay, showed replies and completed tools while a fixture turn was still
  working. Observation added no model requests.

- Final P0/P1 and Codex resume working tree: all 385 no-hardware tests passed.
  Android pairing contract checks, the debug APK build and `git diff --check`
  passed. Pixel XL motion recording: `~/.local/state/deskhelm/qa/android-drawer-motion.mp4`.

- LAN pairing: the 368 existing no-hardware tests and three additional LAN
  checks passed. Android debug assembly and lint passed (three warnings,
  including the reviewed pinned trust manager). Operator-only API access,
  QR expiry/rotation/replay, single-winner redemption, persistent identity
  and revocation were exercised. The physical Wi-Fi check used a simulated
  host and the actual Android app.

- 2026-12-02 working tree: 368 no-hardware tests in the voice-runtime
  environment, 73 Chrome browser checks, 11 JS modules parsed and
  `git diff --check` passed. The existing host-link subprocess test still
  emits a ResourceWarning.
- A disconnected page keeps the last session activity label and hides its
  live dot until the next synchronized snapshot. Impeccable exceptions
  cover the live status indicator and Markdown quote border in their
  respective files.
- Android 10 / Chrome 158 over wireless ADB: an actual phone prompt and
  one-time `/usr/bin/true` approval reached Codex 0.172.0. Native
  `codex resume <id>` then recalled that command and the previous words.
  The test thread contained exactly five requested user turns. After a
  second thread and a return to the first, both stale phone commands
  returned `target_not_found`. The first exploratory phone prompt used
  a diagnostic launcher following a v0.3.0 failure, then the delivery
  build passed the approval/native/managed round trip.
- Physical phone plus desktop Chrome using a scripted host: one phone
  prompt per view, same answer after Android background/foreground, and
  one decision for opposing controls. Real keyboard and orientation
  changes kept Send reachable and the draft intact.

- Full suite in the voice runtime without `PYTHONPATH`: 351 tests pass at
  0.3.0 (340 at 0.2.0, 289 at 0.1.0), including a replay transcript of both
  ways a Codex async question is answered. The root environment passes every
  test except the ASR provider tests, which need NumPy.
- `tools/check-web-page.py`: all 51 browser checks pass in Chrome with the
  page's CSP enforced, including question cards, a half-typed answer kept
  while the session changes, approval details, a declined tool, and an
  approval rebuilt after a Bridge restart.
- 2026-11-04, live with Codex CLI 0.166.0 on a private Bridge: a question
  answered on the page reached Codex, which replied with the answer, and the
  TUI took it off its queue; a question answered in the TUI (`shift+←`, then
  Enter) showed on the page with its answer; no raw reply appeared.
- 2026-11-04, live with the 0.2.0 code: Claude Code 2.1.312 showed each
  approval's path or command, approved and rejected from the page, read the
  refused tool as declined, and stopped mid-table; Grok 1.0.60 showed
  `seq 1 5` once between two replies; Codex CLI 0.166.0 showed the command of
  its approval, `/quit` exited 0 with nothing left behind, and with an
  approval pending its host reopened on a replaced Bridge within 3.5 s.
- One Grok run right after a reboot, made alongside a Claude check, never
  became ready and its host exited 1. A direct ACP probe, a hand-started
  host, and a rerun all worked; the cause is unknown.

## Remaining Work

- Choose a repository license. The repository is public and has no license
  file.
- Phase 5 hardware transport remains open. The first gateway is deployed.
  Extra workstations require explicit key and port allocations.
- Codex `requestUserInput` questions (used in Plan mode) and secret
  questions were not seen live; only fixtures and unit tests cover them.
- Not verified live: Grok approvals (the user's Grok config is
  `always-approve`, and a `GROK_CONFIG` overlay did not change it), so
  whether Grok reports a rejected tool as `failed` is unconfirmed; the Codex
  0.172 interactive picker on the delivery build (direct ID was exercised); a Codex file-change approval's paths (the live
  turn wrote its file through a shell command).
- Codex approval summaries are English while Claude and Grok summaries are
  Chinese.
- The foreground Claude route shows a reply block once it completes. A long
  text block does not stream line by line: Claude Code 2.1.312
  `MessageDisplay` deltas carry ids that match neither the turn nor the
  stored row.
- An in-place upgrade from the v0.4.0 APK to v0.5.0 was not run on a
  device; only the matching signer, package and higher version code were
  checked.
- Claude model switching and interrupt on Android: the APK, link and
  sessions are updated, but no switch or interrupt has been checked on the
  phone yet. Building needs JDK 17 or 21; this machine has only a JDK 25
  runtime, and each build so far used a temporary download.
- ADR 0060 was checked against a scripted fixture, not a live Magpie session
  or the phone. The mod API reports no event when the terminal answers a
  dialog, so such a card stays open until its tool finishes; an operator
  decision in that time arrives after the terminal's and changes nothing. The
  stream-json route still skips thinking.
- Queued prompts and send now were not checked with a live Codex session
  (codex-cli 0.174.0 is installed; the latest recorded Codex check is 0.172)
  or with Grok. Old hosts reconnect to a 0.6.0 Bridge without `steer`, so
  send now appears only after each terminal restarts with 0.6.0. An older
  Android build cannot send prompts to a 0.6.0 Bridge.
- Left from the review: a streamed reply still redraws its whole message,
  throttled by its length; the 5 s SSE send timeout may cut a large snapshot
  to a slow remote browser; `tests.test_host_link` leaves a ResourceWarning;
  test Bridges write their log to the user's `$XDG_RUNTIME_DIR/deskhelm/`.
- The v1 voice turn timing record (ADR 0029) has no v2 equivalent, and the
  voice host does not enable advisory VAD.
- Every replay transcript is synthetic; recording a live one needs an
  operator decision and review.
- Voice selection: production VAD is unselected; Paraformer is the alpha
  ASR, not a final choice; SenseVoice's FunASR Model License 1.1 and Piper's
  GPL runtime need review before packaging.

## Risks

- The Codex app-server WebSocket transport is experimental, so the Codex host
  is Alpha-only. It cannot attach to an unrelated plain `codex` process, and
  secret questions stay in the TUI.
- DeskHelm runs from a source checkout: the Codex relay is
  `tools/run-with-pty.py`, and the voice host locates the checkout. A wheel
  install is not supported.
- A process from another release is not refused at the handshake: a 0.1.0
  host is disconnected by a newer Bridge at its first tool completion, a
  0.3.0 host by a 0.2.0 Bridge at its first question, and either then
  reconnects again.
- Approval tracking is bounded at 16 per session; the interaction window is
  bounded and is not history.

## Operator Notes

- After pulling, resynchronize both environments: `uv sync --extra ptt
  --locked` at the root and `uv sync --locked --python 3.12` in
  `voice/runtime`.
- When upgrading, stop every DeskHelm process (agent sessions, `deskhelm
  web`, `deskhelm dashboard`, voice) and the background Bridge (`pkill -f
  deskhelm_core`), then start them again; the first session starts a new
  Bridge.
- For live checks, keep tests off the user's Bridge: Codex accepts a private
  `XDG_RUNTIME_DIR`; isolate Grok and Claude with a hand-started Bridge and
  `--socket`. Give prompts absolute paths, because a nested Claude in the
  agent sandbox believes it works in the sandbox's directory.
- `deskhelm codex --voice` needs the configured USB microphone; without it,
  add `--default-source`. The voice host logs to `codex-<digest>-voice.log`
  and the Bridge to `bridge.log`, both in `$XDG_RUNTIME_DIR/deskhelm/`.
- Through the user's remote Magpie gateway (0.1.3533), a long Claude session
  in auto mode fails every request with `argument list too long`; leave auto
  mode or resume with `--dangerously-skip-permissions`. Details are in
  `~/Documents/fedora_enhance/docs/terminal/claude-magpie-ssh.md`.
- `t.sh` is a local script and stays untracked.
