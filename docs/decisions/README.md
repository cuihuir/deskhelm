# Architecture Decision Records

文件命名格式为 `NNNN-short-title.md`。每条 ADR 至少记录背景、候选方案、决定、影响和状态。

Current voice decisions include
[`0013-select-webrtc-and-silero-vad-baselines.md`](0013-select-webrtc-and-silero-vad-baselines.md),
which fixes the first reproducible external-audio VAD candidates without making
a final production selection.

[`0014-use-paraformer-as-initial-streaming-asr-baseline.md`](0014-use-paraformer-as-initial-streaming-asr-baseline.md)
pins the first licensed streaming ASR baseline and records why it is not yet the
sole production default.

[`0015-use-piper-as-initial-notification-tts-baseline.md`](0015-use-piper-as-initial-notification-tts-baseline.md)
selects Piper for low-latency notification experiments while retaining Kokoro
as the quality candidate and deferring the final production choice.

[`0016-explicit-local-audio-selection-and-diagnostics.md`](0016-explicit-local-audio-selection-and-diagnostics.md)
defines default/manual stable-device selection and privacy-safe explicit local
audio diagnostics without prematurely activating production voice models.

[`0017-correlate-external-ptt-press-and-release.md`](0017-correlate-external-ptt-press-and-release.md)
adds targeted external PTT controls and prevents stale or cross-session release
commands from stopping an unrelated capture.

[`0018-opt-in-provisional-local-voice-composition.md`](0018-opt-in-provisional-local-voice-composition.md)
composes PipeWire, Paraformer, and Piper behind an explicit Bridge opt-in while
deferring VAD until the gateway has a real streaming capture path.

[`0019-advisory-live-vad-with-ptt-fallback.md`](0019-advisory-live-vad-with-ptt-fallback.md)
attaches optional live VAD as bounded activity observation while keeping PTT
release authoritative and isolating VAD failure from final ASR.

[`0020-evaluate-sensevoice-as-second-asr-baseline.md`](0020-evaluate-sensevoice-as-second-asr-baseline.md)
selects a compact final-only SenseVoice/sherpa-onnx comparison while recording
its non-streaming boundary and custom model-license risk.

[`0021-bounded-voice-recovery-and-device-rebind.md`](0021-bounded-voice-recovery-and-device-rebind.md)
defines retry boundaries, cancellation points, PipeWire session recovery, and
strict default/manual device rebinding.

[`0022-bounded-multi-phrase-asr-diagnostic.md`](0022-bounded-multi-phrase-asr-diagnostic.md)
defines repeatable phrase selection, fresh captures, per-phrase confirmation,
and privacy-safe batch output for coding-command comparisons.

[`0023-one-by-one-asr-readiness-handshake.md`](0023-one-by-one-asr-readiness-handshake.md)
adds an opt-in bounded stdin handshake before each phrase capture so
chat-driven diagnostics do not race automatic prompt transitions.

[`0024-bounded-asr-timeout.md`](0024-bounded-asr-timeout.md) adds a bounded
Voice Gateway ASR deadline, fixed timeout failure, and explicit retry boundary
without claiming hard cancellation for native provider calls.

[`0025-isolated-whisper-cpp-shim-provider.md`](0025-isolated-whisper-cpp-shim-provider.md)
keeps the whisper.cpp fallback behind a pinned, DeskHelm-specific C ABI and
explicit provider opt-in without adding native dependencies to Bridge.

[`0026-local-voice-alpha-profile.md`](0026-local-voice-alpha-profile.md)
selects the explicit Paraformer/Piper local alpha, defines its reusable
environment-injected startup profile, and publishes fixed privacy-safe voice
failure guidance without blocking text or Agent work.

[`0027-right-alt-ptt-and-ime-scope.md`](0027-right-alt-ptt-and-ime-scope.md)
defines an explicit terminal right-Alt PTT mode and future hardware controller,
while reserving arbitrary application text entry for IBus/Fcitx integration.

[`0028-voice-latency-observability.md`](0028-voice-latency-observability.md)
defines privacy-safe TTS and PipeWire handoff timing without claiming actual
speaker-first-audio measurement.

[`0029-private-voice-agent-turn-timing.md`](0029-private-voice-agent-turn-timing.md)
defers acoustic loopback and defines bounded, local numeric timing for a
Voice-originated Agent turn without exposing interaction content.

[`0030-notification-gated-agent-speech.md`](0030-notification-gated-agent-speech.md)
keeps all Agent response content silent and uses fixed notifications only for
completion, failure, approval, or required user input.

[`0031-operator-configured-project-working-directories.md`](0031-operator-configured-project-working-directories.md)
maps opaque project identities to bounded operator-approved Agent working
directories without accepting filesystem paths from adapters or protocol data.

[`0032-pinned-noisy-conversation-vad-evidence.md`](0032-pinned-noisy-conversation-vad-evidence.md)
adds a backward-compatible annotated conversation/noise manifest, bounded
candidate sweeps, and a privacy-safe live timing diagnostic while keeping VAD
advisory and leaving the production default unselected.

[`0033-bidirectional-codex-app-server-adapter.md`](0033-bidirectional-codex-app-server-adapter.md)
selects the experimental Codex app-server Unix WebSocket protocol for an
Alpha-only bidirectional manual-session adapter with bounded thread discovery,
privacy-safe notifications, and exact-phrase voice approval decisions.

[`0035-bridge-native-tui-dashboard.md`](0035-bridge-native-tui-dashboard.md)
defines the TUI Dashboard as a replaceable Bridge client, separates cursor,
selection, focus, and attention, and defers PTY ownership and remote session
supervision to later versioned capabilities.

[`0036-local-loopback-web-client.md`](0036-local-loopback-web-client.md)
adds a loopback Codex-layout web client that fans one state subscription and
one interaction subscription out to browsers. Selecting a thread does not
focus it, and the page does not create sessions or replay history.

[`0037-session-catalog-and-model-selection.md`](0037-session-catalog-and-model-selection.md)
adds a read-only session catalog for models, MCP status, and skill names, plus
a `configure_session` control that applies on the next new Codex turn.

[`0038-shared-user-bridge-attached-sessions.md`](0038-shared-user-bridge-attached-sessions.md)
puts every default Alpha session on one user bridge. Web and later clients
attach once. Explicit `--socket` stays a private bridge. This slice does not
add a remote app or an IM channel.

[`0039-observe-right-alt-without-grabbing.md`](0039-observe-right-alt-without-grabbing.md)
keeps right-Alt PTT on keyd's virtual keyboard and stops the exclusive grab.
One listener is a flock. The desktop keeps every other key.

[`0040-transparent-agent-supervision.md`](0040-transparent-agent-supervision.md)
puts Codex, Claude, and Grok on one bridge. Session query and the catalog
carry each runtime's capabilities, and every client reads the same fields.

[`0041-vendor-thread-follow.md`](0041-vendor-thread-follow.md)
starts one new Codex turn when steer reports that no turn is active. The
page stays on the existing interaction pipe.

[`0042-one-user-message-per-prompt.md`](0042-one-user-message-per-prompt.md)
publishes each accepted prompt once on the interaction plane. A vendor echo
of that same text is not published again.

[`0043-architecture-v2.md`](0043-architecture-v2.md)
turns the Bridge into a single-threaded control plane, moves each agent into
a session host process and voice into its own host, and gives every surface
one console projection. Phases 0 to 4 shipped in DeskHelm 0.1.0. It
supersedes ADRs 0002, 0007, 0008, and 0031 and amends others; the status line
of each affected ADR says what changed.

[`0044-server-built-transcript-and-module-page.md`](0044-server-built-transcript-and-module-page.md)
folds interaction events into a server-built transcript that any surface can
reuse, sends the page revisioned patches, and rebuilds the page as plain ES
modules with no build step. It also makes the Bridge publish how each
approval ended and keep whole replies, not their deltas, in its window.

[`0045-tool-outcomes-and-request-details.md`](0045-tool-outcomes-and-request-details.md)
makes a tool's completion state whether it completed, failed, or was
declined, and lets a request carry its detail, such as a command line, to the
operator only, so an approval says what it would allow. It drops
compatibility with DeskHelm 0.1.0.

[`0046-answering-agent-questions.md`](0046-answering-agent-questions.md)
lets an input request carry its questions and options, adds an operator-only
`answer` command, and makes Codex's questions, including the
`request_user_input_async` questions it does not wait on, answerable on the
page.

[`0047-codex-native-thread-bindings.md`](0047-codex-native-thread-bindings.md)
binds Codex controls to a single confirmed native thread selection.

[`0048-native-android-operator.md`](0048-native-android-operator.md)
defines the installed Android operator and its use of the host's shared
session projection.

[`0049-lan-qr-pairing.md`](0049-lan-qr-pairing.md) defines the terminal QR,
pinned TLS connection, persistent device credentials and host revocation for
the Android operator on a local network.

[`0050-public-operator-relay.md`](0050-public-operator-relay.md) extends
native pairing across a project-operated or self-hosted OpenSSH TCP relay.

[`0051-native-operator-session-launch.md`](0051-native-operator-session-launch.md)
defines opt-in native session creation from a paired device, local project
allowlists and host-scoped launch receipts.

[`0052-native-session-presence.md`](0052-native-session-presence.md) defines
read-only discovery of native agent terminals and the lifetime of their leases.

[`0053-operator-prompt-attachments.md`](0053-operator-prompt-attachments.md)
defines explicit file delivery from the operator to a managed agent.

[`0054-codex-shell-launch.md`](0054-codex-shell-launch.md) defines opt-in
Codex shell routing and operation on the existing terminal RPC connection.

[0055 · Shared operator actions](0055-shared-operator-actions.md) has the
workstation say what a session can take now, so Web and Android stop inferring it.

[0056 · Claude Code session handoff](0056-claude-native-session-handoff.md)
defines the single-writer handoff between the native terminal and a managed
Claude stream.

[0057 · Foreground Claude Code integration](0057-claude-native-terminal-bridge.md)
binds Web and Android controls to a live Claude Code terminal through a
session-scoped mod.

[0058 · Claude operator settings and interrupt](0058-claude-operator-settings-and-interrupt.md)
lets Web and Android switch that terminal's model and effort and interrupt its
turn, with the choice saved as Claude saves its own.

[0059 · Queued prompts and send now](0059-queued-prompts-and-send-now.md)
queues a prompt sent during a turn in the Bridge until the turn ends, and lets
the operator send it into the running turn or withdraw it.

[0060 · Open Claude approvals and visible thinking](0060-claude-open-approvals-and-visible-thinking.md)
keeps a foreground Claude approval open while its terminal dialog waits, and
shows the visible text of thinking blocks with the replies.

[0061 · Working directories for Android and Web](0061-operator-directory-browser.md)
defines opt-in roots, directory browsing and verified session selection.

[0062 · Reopen the connection menu](0062-reattachable-serve.md)
separates the terminal from its listeners and records how confirmed working
directories persist and change while the service is running.

[0063 · Claude questions on Android and Web](0063-claude-operator-questions.md)
routes a complete answer to the original Claude tool call on both transports.

[0064 · MIT license](0064-mit-license.md)
licenses DeskHelm's own source under MIT and leaves speech components under
their own terms.

[0065 · Session image previews](0065-session-images.md)
keeps bounded image snapshots outside the Bridge and authorizes each preview against its session.

[0066 · Claude 后台会话和操作端标题](0066-claude-background-sessions.md)

[0072 · Codex 本机图片帧独立限额](0072-codex-image-frames.md)
本机 Codex 连接可传整张图片，Bridge 帧限额不变。

[0073 · Claude 状态栏同步到操作端](0073-claude-status-line.md)
在本机执行用户的状态栏命令，只把输出交给 operator 显示。

[0074 · 只读查看子代理](0074-subagent-view.md)
子代理各有独立的有界窗口，不影响主会话的状态和窗口。

[0075 · 在连接菜单管理多个网关](0075-gateway-menu.md)
一个连接服务同时持有多个公网网关，各自启用或停用并记住选择。

[0076 · Android 会话通知](0076-session-notifications.md)
可选的前台服务保持连接，在通知上批准或拒绝，锁屏只显示状态。

[0077 · 桌面管理器与本机管理接口](0077-desktop-manager.md)
图形界面经连接服务的私有套接字发送结构化请求，与终端菜单共用状态和规则。

[0078 · 暂停远程访问](0078-pause-remote-access.md)
一次断开局域网和全部网关，保留配对、网关选择和本机 Web，重启后仍保持暂停。

[0079 · Windows 后台与 Codex Desktop](0079-windows-codex-desktop.md)
沿用 Python 后台，用 Go 代理与桌面应用共用同一会话，本机连接改为带双向验证的回环端口。

[0080 · 内置 SSH 客户端与网关邀请](0080-gateway-invitations.md)
Windows 粘贴一段邀请即可连接自建网关，隧道由自带的 Go 程序保持。

[0081 · 桌面管理器更新](0081-desktop-updates.md)
定期检查 GitHub 发布，Windows 经确认后校验并安装，Linux 打开发布页。

[0082 · 界面语言](0082-interface-languages.md)
各端可选中文、英文或跟随系统，请求自带语言，电脑端按请求返回文案。

[0083 · 首次启动即可接入](0083-join-codex-from-first-launch.md)
安装时启用终端集成，直接运行 codex 或 claude 会按需启动本机服务。

[0084 · AppImage](0084-appimage.md)
一个文件包含全部内容，首次打开时装到用户目录，再打开管理器。
