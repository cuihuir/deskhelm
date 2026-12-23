# Research

存放尚未转化为工程决策的外部调研材料。

每份硬件参考调研至少应包含：

- 项目名称和原始链接。
- 主要功能、主控和关键器件。
- 原理图、PCB、BOM、固件和结构文件的完整性。
- 开源许可证及商用限制。
- 是否有实物验证、版本记录和社区反馈。
- 可复用部分、不可复用部分和技术风险。

## Software Research

- [`2026-12-23-claude-background-sessions.md`](2026-12-23-claude-background-sessions.md) —
  Claude Code 后台会话的多终端附接、Mod 事件、历史读取及守护进程环境差异。

- [`2026-11-25-mobile-operator-relay.md`](2026-11-25-mobile-operator-relay.md) —
  手机以 operator 表面接入本机 DeskHelm；VPS 只做端到端加密字节拼接，不复用
  现有 frps，也不改 sing-box。尚未立 ADR。
- [`2026-09-04-voicestudio-review.md`](2026-09-04-voicestudio-review.md) —
  VoiceStudio 的 ASR/TTS 选型、运行时隔离、部署和本地语音协议经验。
- [`2026-08-14-local-voice-stack.md`](2026-08-14-local-voice-stack.md) — Linux
  本地语音栈与 Voice Gateway 调研。
- [`2026-08-17-agent-io-design-lessons.md`](2026-08-17-agent-io-design-lessons.md)
  — 公开 Agent I/O 项目的流式协议、adapter、fixture、可观测性和可靠性经验。
- [`2026-08-18-pipewire-preflight.md`](2026-08-18-pipewire-preflight.md) — 本机
  PipeWire 工具、默认设备和 Provider 实现前置约束。
- [`2026-08-18-esp32-s3-audio-transport.md`](2026-08-18-esp32-s3-audio-transport.md)
  — ESP32-S3 的 Wi-Fi/BLE 控制分工、Opus 参数建议和本地 USB 音频路径。
- [`2026-08-18-vad-candidates-and-first-benchmark.md`](2026-08-18-vad-candidates-and-first-benchmark.md)
  — WebRTC 与 Silero ONNX 的候选依据、外部音频清单和首轮真实观测。
- [`2026-08-18-paraformer-first-benchmark.md`](2026-08-18-paraformer-first-benchmark.md)
  — Paraformer 流式中文/英文样本、首个 partial 估算、资源占用和准确率边界。
- [`2026-08-18-piper-kokoro-first-benchmark.md`](2026-08-18-piper-kokoro-first-benchmark.md)
  — Piper 与 Kokoro 的首轮延迟、资源、中断、许可和 ASR 可懂度代理对比。
- [`2026-08-19-local-audio-diagnostics.md`](2026-08-19-local-audio-diagnostics.md)
  — PipeWire 默认/手工设备选择、隐私安全实机输入输出诊断与启动边界。
- [`2026-08-19-local-voice-runtime-and-live-path.md`](2026-08-19-local-voice-runtime-and-live-path.md)
  — Paraformer/Piper 统一运行时、容器 PipeWire 边界与真实 PTT-ASR-TTS
  播放链路测量。
- [`2026-08-19-controlled-live-asr-diagnostic.md`](2026-08-19-controlled-live-asr-diagnostic.md)
  — 公开短语麦克风/ASR 诊断契约、两次未说话负对照，以及首轮用户确认
  朗读后的 VAD 活动、关键词、CER、延迟与同步证据。
- [`2026-08-19-sensevoice-second-asr-baseline.md`](2026-08-19-sensevoice-second-asr-baseline.md)
  — SenseVoice/sherpa-onnx 与 whisper.cpp 选择、不可变制品、许可边界和
  首轮公开音频对比。
- [`2026-08-19-provider-recovery-and-device-change.md`](2026-08-19-provider-recovery-and-device-change.md)
  — ASR、PipeWire 进程恢复和默认/手工设备变化的确定性证据与未完成的
  实机验证。
- [`2026-08-19-multi-phrase-asr-diagnostic.md`](2026-08-19-multi-phrase-asr-diagnostic.md)
  — 多条中文/中英混合编码命令的批量诊断边界、隐私契约和实测待办。
- [`2026-08-20-whisper-cpp-fallback.md`](2026-08-20-whisper-cpp-fallback.md)
  — whisper.cpp 的官方运行时/API/模型/许可证事实、DeskHelm 适配风险和
  下一阶段 native provider 原型边界。
- [`2026-08-26-vad-noisy-conversation-expansion.md`](2026-08-26-vad-noisy-conversation-expansion.md)
  — AMI 对话、ESC-10 真实噪声、WebRTC/Silero 参数扫描和实时 PipeWire
  负对照的第二轮 VAD 证据。
