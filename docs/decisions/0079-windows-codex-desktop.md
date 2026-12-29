# ADR 0079：Windows 后台与 Codex Desktop 同时使用

2026-12-29，方向已采纳。第 1 至 3 步已实现，其余未实现。落实 [ADR 0068](0068-desktop-control-center-and-go.md)，
依据见 Wine 实测（本地研究记录，2026-12-29）。

## 背景

Codex Desktop 打开的线程只允许一个写者，第二个 app-server 会被拒绝。实测 `CODEX_CLI_PATH` 可让桌面应用
经一个代理启动后端，代理与手机端共用同一条 app-server 连接，消息和审批两边同步。

## 决定

- 沿用 Python 的 Bridge、宿主和 HTTP 投影，随 Windows 安装包附带固定版本的 Python 运行时，用户无需安装。
  不为 Windows 重写已验证的核心；ADR 0068 的分阶段 Go 迁移不变。
- 代理是单独的 Go 程序。桌面应用启动它，它启动应用自带的 `codex.exe`，原样透传 stdio。DeskHelm 未运行或
  出错时，桌面应用必须照常工作。代理只转发和分流，会话、审批与租约规则留在 Python 宿主。
- 桌面应用拥有 app-server 的生命周期。它退出，会话租约随之结束。
- 本机端点：Linux 仍用仅属主可访问的 Unix 套接字。Windows 版 Python 没有 Unix 套接字，改用只监听
  `127.0.0.1` 的随机端口。端口和随机密钥写入 `%LOCALAPPDATA%\DeskHelm\run`，由用户目录的访问控制保护。
  双方先用 HMAC 互相证明持有密钥，密钥不经连接发送，因此占用旧端口的进程得不到它。
  管理员和同一用户的进程不在防护范围内，与 Linux 相同。

## 步骤

1. Bridge、客户端和宿主连接在 Windows 上运行。
2. Go 代理与 Codex Desktop 宿主：线程选择、提示、流式回复、审批、提问和中断。
3. 局域网监听、证书、配对与设备凭据，以及连接服务和管理器后台。
4. 安装包，以及让从开始菜单启动的应用使用代理的方式；可完整撤销。
5. Windows 实机验收。

## 第 2 步：代理与宿主

代理是 `desktop/cmd/deskhelm-codex`，宿主是 `python -m deskhelm_codex_adapter.desktop_host`。宿主在运行目录
提供本机端点 `codex-desktop.sock`，代理带退避去连接。应用的流量逐字节透传，不因宿主而等待或改动；发往宿主的
队列有界，溢出只断开宿主。

代理到宿主的信封是有界 NDJSON，每条说明方向：

| 信封 | 内容 |
| --- | --- |
| `hello` | 版本 1、代理实例、`experimentalApi`、`userAgent` |
| `thread` | 成功的 `thread/start`、`resume`、`fork` 结果，去掉历史轮次 |
| `message` | `from` 为 `app` 或 `codex`。应用的请求只给摘要（`digest`）：方法、线程和工作区字段 |
| `ready` | 重放结束 |
| `answered` | 宿主某次回答的 `seq` 以及是否已写给 codex |

宿主到代理只有 `request`（ID 须带 `deskhelm-` 前缀，其响应只回宿主）和 `answer`。

- 先到先得：一个服务端请求只把第一个回答写给 codex。宿主的每次回答都得到 `written` 真或假的确认。
  假表示应用先答，回执为 `undelivered`；写出后连接断开则结果未知，回执为 `dispatch_failed`，不重发。
  应用先答时卡片按原生方式关闭。宿主回答之后应用迟到的回答被代理丢弃。
- 代理按线程缓存选择结果、`initialize` 事实和未答复的服务端请求，均有界，线程关闭或卸载时丢弃，
  因此晚启动的宿主能得到已打开的线程。
- 每个符合条件的已打开线程是一个独立会话，各有新的不透明键：只限用户线程，`cwd` 须为绝对路径，
  `project_id` 取其目录名，路径不进入 Bridge 帧。重复 `resume` 保留会话；`cwd` 改变、取消订阅、归档、
  关闭或卸载使其退出。代理连接断开时租约按 ADR 0047 挂起，同一代理实例在 15 秒内回来则沿用原键。
- 应用在每次 `turn/start` 都带 `environments`，其中的 `cwd` 就是线程自己的目录，各环境的根目录列表
  也包含它（0.180.0-alpha.5.1 实测）。因此只有显式的 `cwd` 或某个环境的 `cwd` 与线程不同才算改变工作区；
  摘要只保留各环境的 `cwd`。这一点偏离了 TUI 代理“出现 `environments` 即退出”的规则。
- 应用会为启动前检查另起一个从不发送 `initialize` 的代理实例。代理在 `initialize` 得到成功响应后才连接宿主，
  这样的实例不建立会话，也不占用连接。多个实例可以并存，宿主最多接受 2 条连接、8 个线程。
- 宿主的审批票据 300 秒后过期，与 TUI 代理相同；过期后应用里的卡片仍可回答。
- 代理只转发固定名单内的通知，不订阅 token 增量，日志不含内容、提示、路径或密钥。
- Windows 上代理用作业对象约束 `codex.exe`，按 `DESKHELM_CODEX`、否则按父进程映像旁的
  `resources/codex.exe` 找到真实程序，并拒绝运行自身。

Wine 实测（Windows 版 Python 3.13、minimax-m3）：经代理打开应用；Bridge 提示出现在应用窗口且只执行一次；
经 Bridge 批准后应用卡片关闭、文件写入；在应用里拒绝；应用自己发一轮后会话键不变；宿主晚启动仍得到线程；
结束宿主后应用照常工作。未测：作业对象和退出码在 Wine 下的表现、提问、多线程同时打开、Windows 实机。

## 第 3 步：连接服务与管理器

- 首个 Windows 版本包含本机 Web、局域网配对、设备列表与撤销、暂停与恢复、启动与停止、会话列表。
  公网网关、目录授权与新建会话、终端菜单、原生终端发现暂不提供。后台在状态的 `unsupported` 中列出
  （`deskhelm_cli.features`），对应请求返回 `unsupported`，管理器隐藏或说明，不提供后再失败。
- 管理器仍以 JSON 行经 stdio 驱动 `_manager`，后者经本机端点连接独立的连接服务。请求循环和
  `Management` 规则只有一份。HMAC 证明取代 `SO_PEERCRED`，服务由状态目录中的锁文件保证唯一。
- Windows 没有 `openssl` 命令。`deskhelm-cert`（Go 标准库）生成并校验同样的自签 P-256 叶证书，私钥只经
  管道传递。它位于安装目录，或由 `DESKHELM_CERT` 指定。Android 仍固定叶证书的 SHA-256。
- 私有状态在 `%LOCALAPPDATA%\DeskHelm`，由用户目录的访问控制保护，仍拒绝符号链接和重解析点。
  监听端口使用 `SO_EXCLUSIVEADDRUSE`。局域网地址只取已连接的以太网和无线网卡，多个时仍由用户选择。
- 管理器按自身位置找 `python\python.exe`（`--deskhelm` 或 `DESKHELM_PYTHON` 可覆盖），不打开控制台窗口，
  每个用户只运行一个实例。登录时启动默认关闭，只写 HKCU Run 中自己的 `DeskHelm` 值，
  其他程序写入的同名值保持原样。它只把管理器打开到托盘，不启动监听。

## 接入开关

管理器写入或删除当前用户的 `CODEX_CLI_PATH`，指向安装目录中的 `deskhelm-codex.exe`，并广播环境变更。值指向其他
程序时只说明，不修改。重新打开 Codex 后生效，卸载时只删除自己的值。`desktop_host` 随连接服务启动，之后独立运行，
与 Bridge 一样；它未运行时管理器提示修复，桌面应用不受影响。

## 未决与风险

- 未找到 `CODEX_CLI_PATH` 的公开承诺，应用更新可能使其失效。届时须退回“仅发现”，不影响桌面应用。
- 用户级环境变量会影响所有读取它的 Codex 入口，也可能与用户已有的值冲突，须在实机比较其他方式。
- Wine 不能证明沙盒、命令输出、AppX 启动、休眠和文件访问控制，均须实机验证。
- 第 3 步只在 Wine 中验证。托盘、登录启动的实际效果、多网卡筛选和防火墙提示须实机验证。
