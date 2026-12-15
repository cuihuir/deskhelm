# DeskHelm 如何接入原生会话

用户在电脑的项目目录启动 Agent，在手机上读回复、看 diff、批准一次操作，回到终端后继续同一段工作。这个往返决定了三个归属：**厂商拥有可恢复的会话，工作站拥有本次可操作的连接，客户端拥有自己的浏览位置和草稿。** [架构图](native-session-control.html) · [产品目的及 Paseo、herdr 的试用背景](../product/README.md#为什么还需要-deskhelm)

本文按 `next` 工作树描述现状。末节单列设计提案和待验收的能力。

## 工作站上运行什么

| 部件 | 何时运行 | 它负责什么 |
|---|---|---|
| Bridge 与发现进程 | 运行 `deskhelm` 时先检查二者，缺少时启动。可在 `deskhelm init` 中启用登录自启 | 发现进程只根据本机可验证的元数据报告在线终端。Bridge 通过 Unix socket 接受宿主与客户端，管理活动会话、焦点、票据和命令回执。登录自启与 `deskhelm --background` 只运行本机服务。[启动与发现](../../bridge/deskhelm_cli/discovery.py) · [Bridge 核心](../../bridge/deskhelm_core/core.py) |
| 会话宿主与厂商驱动 | 每个接入的人工会话有独立宿主 | 驱动接收厂商事件，声明可执行的操作，宿主与 Bridge 的连接构成会话租约。Codex 使用私有 app-server 和原生 TUI 的 RPC 通道。前台 Claude Code 使用本次启动加载的原生 mod，显式交接使用 stream-json，Grok 使用 ACP。厂商执行工具并应用自己的权限策略。[宿主](../../bridge/deskhelm_host/) · [驱动](../../adapters/) |
| 桌面与手机监听器 | `deskhelm` 打开连接管理，启动或复用 Web、局域网和已配置的中继 | 每个监听器以 operator 身份连 Bridge，复用同一段代码把事件归并为会话列表、消息、工具结果和票据。它们可以独立运行，有各自的连接、鉴权和视图修订号；只使用手机时也可以直接启动配对监听器。[WebSurface](../../bridge/deskhelm_web/server.py) · [LanSurface](../../bridge/deskhelm_web/lan.py) · [消息归并](../../bridge/deskhelm_client/transcript.py) |
| 操作端 | 用户打开终端 Dashboard、Web 或原生 Android App | Web 与 APK 读取 HTTP 快照和 SSE 增量，主动操作走 HTTP 请求，各端自行排版。Dashboard 直接连接本机 socket；可选语音端仅能操作显式聚焦的会话，接收受限状态。浏览另一条会话不会改变语音焦点。[协议与分层输出](../../protocol/deskhelm-v2.md) |

**看见、操作、恢复各需要不同的证据。** 发现了一个前台进程，只能证明它在线；远程输入还需要活着的宿主和可寻址的厂商会话；退出后能否续聊，取决于厂商持久化的线程和原生恢复入口。DeskHelm 的内存活动窗口服务于当前显示，厂商历史才用于第二天的恢复。[只读发现](../decisions/0052-native-session-presence.md) · [线程绑定](../decisions/0047-codex-native-thread-bindings.md)

## 一条原生会话如何接入

| 启动方式 | 从终端到客户端的结果 |
|---|---|
| 在启用 Bash/Zsh 集成的终端运行 Codex | 运行 `deskhelm`，输入 `0` 收起菜单。随后 `codex`、指定模型、显式 `--yolo` 或同项目 `codex resume` 等受支持调用走各自的宿主。宿主先检查 CLI 是否接受远程终端参数，再依据原生 TUI 确认的线程、工作区和权限发布可写绑定。两个同目录终端仍是两个目标。[shell 入口](../../bridge/deskhelm_cli/shell.py) · [绑定与回退规则](../decisions/0054-codex-shell-launch.md) |
| 在启用 Bash/Zsh 集成的终端运行 Claude Code | 运行 `deskhelm` 并输入 `0` 收起菜单后，在项目目录运行 `claude` 或 `claude --resume <UUID>`。本次启动的 mod 通过私有 Unix socket 报告当前原生会话。Web 或 Android 可以向空闲会话发送文字，原终端保持运行。适用的权限请求可由终端或操作端答复一次。[前台 Claude 接入](../decisions/0057-claude-native-terminal-bridge.md) |
| 交接 Claude Code | 在只读行复制接力命令，退出普通 Claude，在原项目运行 `deskhelm agent claude resume <UUID>`。宿主核对 Claude 确认的原生 ID 后发布新的 Bridge 会话键。停止宿主后可用 `claude --resume <UUID>` 回到原生终端。[Claude 交接规则](../decisions/0056-claude-native-session-handoff.md) |
| 显式运行 `deskhelm codex` 或 `deskhelm agent claude\|grok` | 对应宿主把已声明的消息、工具和审批提供给操作端。Grok 与原生 CLI 的同 ID 往返仍待验收。[厂商验收记录](mobile-native-sessions.md) |
| 未通过受支持方式接入的 Codex、Claude 或 Grok | 发现进程能确认的人工终端进入默认折叠的「仅发现」。点开可查看接手方式，保留原对话和草稿。发现过程不调用厂商 resume，不解释终端画面为批准，也不向终端注入按键。[发现约束](../decisions/0052-native-session-presence.md) |

在 Codex 和前台 Claude Code 中，厂商用原生 ID 恢复会话，Bridge 用完整地址 `agent_id + session_id + project_id` 路由本次操作。原生 TUI 切换或清空会话后会取得新的可写绑定，旧页面的命令仍指向原来的键。宿主持续存活且原生选择未变时，仅 Bridge 重启可以重开原键。[Codex 绑定](../decisions/0047-codex-native-thread-bindings.md) · [Claude 绑定](../decisions/0057-claude-native-terminal-bridge.md)

## 跟一次「批准一次」

| 时刻 | 经过哪条路 | 用户能据此知道什么 |
|---|---|---|
| Codex 请求运行一条命令 | 原生请求 → 宿主 → Bridge。宿主保留厂商请求引用，Bridge 分配批准票据。操作视图将供操作端查看的命令详情与票据关联。 | 电脑和手机可以核对同一请求。打开页面、查看文件事件、回放快照都只读已有事实，额外模型轮次为零。 |
| 用户在手机点「批准一次」 | 手机提交命令 ID、完整目标和批准票据；工作站验证设备，Bridge 检查目标、能力及票据有效期，宿主沿厂商发起请求的原通道答复。 | 回执表示本次投递情况。若终端先作出决定，手机按票据的终态收起按钮。 |
| 工具结束，或手机中途断线 | 厂商报告实际工具结果，宿主再向 Bridge 发布事实。手机重连后重新同步快照和待处理项。 | 成功、失败和退出码取自工具报告。可能已投递却缺回执时显示「结果未知」，不自动重发。 |

发送文字沿同一条控制路径。附件在用户点击发送后暂存在工作站项目目录之外，Bridge 仅路由绑定到本次命令和目标的不透明引用。展示回复里的外链图片则由客户端在用户点开后单独读取。工作区文件的作者若未知，就保持未知。[命令与回执](../../protocol/deskhelm-v2.md) · [附件边界](../decisions/0053-operator-prompt-attachments.md)

## 客户端如何抵达电脑

| 入口 | 实际连接 | 信任与作用域 |
|---|---|---|
| 桌面 Web | 浏览器 → 工作站默认回环 HTTP 监听器 → 本机 Bridge | 通过本机访问令牌登录。桌面无需常驻图形客户端。 |
| Android 局域网 | 手机 → 工作站 `deskhelm pair` 的 HTTPS 监听器 → 本机 Bridge | 首次扫码核对工作站证书并兑换一次性配对码，后续使用该设备的凭据。 |
| Android 公网 | 手机 → VPS 分配的 TCP 端口 → 工作站主动建立的 SSH 反向转发 → 工作站回环 HTTPS 监听器 → 本机 Bridge | `deskhelm relay` 调用已配置的工作站启动器。手机 TLS 的两个端点是手机与工作站；VPS 能观察连接元数据，只转发密文。项目提供与用户自建采用同一机制。[公网部署](../../deploy/relay/README.md) |

每台电脑都有独立授权。首次连第二台电脑要单独扫码。Android 同时保存多个配对档案，当前只连接选中的一个；切换后先同步，再允许发送。已有草稿和迟到回执属于原电脑、原会话。现行配对以端点及证书区分，同一台电脑的 LAN 与公网入口也不会自动合并。[Android 配对](../../android/README.md) · [TLS 与撤销](../decisions/0050-public-operator-relay.md)

手机和 Web 的「新建会话」共用工作站的启动接口。`deskhelm` 可为本机 Web、局域网和已配置的公网中继统一授权，也可单独启动 `web`、`pair` 和 `link`。用 `--launch-root` 开放可浏览的目录树，用 `--launch-project` 开放单个目录。用户选择工作目录和 Agent 后，电脑打开 Kitty 终端。客户端等新宿主公布真实会话键，再由用户发出第一条提示。[远程启动契约](../decisions/0061-operator-directory-browser.md)

## 断开哪一层，有什么后果

| 用户动作或故障 | 仍然存在的状态 | 恢复时的行为 |
|---|---|---|
| 关闭 App、断网或公网转发停止 | 厂商进程、会话宿主、本机 Bridge | 本机终端继续工作。客户端重连先同步；公网不缓存离线操作。 |
| Bridge 重启 | 存活宿主、厂商线程与厂商仍在等待的请求 | 宿主重新登记并声明未决请求。旧内存窗口丢失，客户端提示缺口并显示之后的新活动。 |
| 关闭接入的 Codex 或 Claude Code TUI | 厂商保存的原生历史 | 宿主释放绑定。可在原生 CLI 用同一 ID 继续，下次经受支持入口恢复时建立新绑定。 |
| 运行 `deskhelm stop` | 已运行的终端和已接入的宿主 | 停止后台发现，之后普通 Codex 或 Claude 启动走厂商入口。[CLI 入口](../../bridge/deskhelm_cli/__init__.py) |

## 实现边界与下一步

- **已有证据。** 历史真机记录覆盖了 Pixel 经 VPS 接手真实 Codex、批准一次命令，以及退出托管后在原生 CLI 恢复同一 UUID。后续 shell 接入另有 Codex 0.173.0 同目录多终端和 Web 往返记录。两组证据来自不同启动路径。[现场记录](mobile-native-sessions.md) · [shell 接入](../decisions/0054-codex-shell-launch.md)
- **P0 是把两段证据接起来。** 以普通终端的 shell 接入为起点，跑通公网 Android 接手、Web 观察、退出托管、原生恢复。核对同一厂商线程、另一终端未收错消息、围观与重连额外轮次为零。真实 Web/Android Codex 测试核对所用模型为 `gpt-6-luna`。
- **P1 只动一个代码边界。** 目前两端各自解释部分能力与忙闲状态。ADR 0055 提议由工作站在现有 HTTP 投影中增加可选的 `actions`，说明当前可发送、可中断、可配置及不可用原因。客户端仍判断草稿、同步与在途操作；执行时仍由 Bridge 和宿主复核。该字段尚未实现。[提案与兼容策略](../decisions/0055-shared-operator-actions.md)
- **Claude 前台接入实测。** Linux 上的 Claude Code 2.1.312 通过 Chrome 和本地 Messages 测试服务验证了键盘 → Web → 键盘共用同一进程及 UUID，以及终端或 Web 优先处理 Bash 审批。小米 Android 手机另经公网 VPS 接手实际 Claude Code 会话，在原 Zsh 终端与手机间各核对一次随机标记，原终端的进程及会话 UUID 保持一致。[Claude 验收记录](../decisions/0057-claude-native-terminal-bridge.md) · [显式交接规则](../decisions/0056-claude-native-session-handoff.md)
- **后续分别验收。** Grok 的原生恢复仍待实测。Tailscale 的 Wi-Fi／蜂窝切换继续后置。若启用多 Agent 协作插件，群聊展示用户发起、指定接收方且可取消的子任务。群消息和回显不触发新任务。[协作边界](mobile-native-sessions.md#后续协作插件的边界)
