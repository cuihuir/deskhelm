# DeskHelm 产品定位

DeskHelm 让习惯在终端使用编码 Agent 的开发者，离开电脑后仍能在 Android 或 Web 上接着处理同一段工作。电脑运行 Agent，厂商保存原生会话。DeskHelm 把当前回复、工具结果和等待用户决定的事项送到手边，再把用户的明确操作送回原会话。

Android 和 Web 都可以回答 Claude 提问。在 Android 上翻查看历史消息后，点击浮动向下箭头可回到最新消息。自 v0.9.0 起，运行 `deskhelm` 可补启动本机服务并打开连接管理，运行 `deskhelm init` 可选择登录自启。手机与工作站在同一局域网时可扫码连接，外网访问需先配置中继。[Linux 安装](../../README.md#install-on-linux) · [下载 Android APK](https://github.com/cuihuir/deskhelm/releases/download/v0.15.6/DeskHelm-0.15.6-android.apk) · [Android 安装与配对](../../android/README.md#install-the-release)

**目前进度**：Windows 预览版已接入 Codex 桌面应用，电脑和手机可以同时操作同一会话。Windows 与 Linux 共用 [Go + Fyne 桌面管理器](../decisions/0077-desktop-manager.md)。Claude Desktop 的 Code 本地会话、DeepSeek Harness 和官方中继仍在规划中。

## 为什么还需要 DeskHelm

这个项目起于一个具体需求：我在终端让 Codex 改代码，出门后用手机看 diff、回答它的问题。第二天即使没开 DeskHelm，我仍然能用 `codex resume` 继续昨天那条线程；以后再打开 DeskHelm，又能从手机接手。试用 Paseo 和 herdr 数天后，我们决定保留两件事：厂商原生会话可以独立延续，手机也有适合触屏的交互。

**Paseo 满足了手机操作，试用中的断点在回到原生终端。** 它把 Agent、编辑器、终端和 diff 集成在一个工作区，由本机 daemon 管理 Agent，也提供厂商会话导入。项目发起人多次遇到导入失败；在 Paseo 中继续工作并结束会话后，也没能稳定地用厂商 CLI 接回同一段上下文。对只想在已有终端旁加一个手机入口的人，多维护一个工作区和一次导入都会增加负担。[Paseo 项目说明](https://github.com/getpaseo/paseo/blob/476ad7f414a81f8832ca0d93b87b7c85fca8baab/README.md) · [会话导入实现](https://github.com/getpaseo/paseo/blob/476ad7f414a81f8832ca0d93b87b7c85fca8baab/packages/server/src/server/agent/import-sessions.ts)

**herdr 保留了真实终端，试用中的断点在手机屏幕。** 它能让终端在后台继续运行，断开后可以重连。发起人试用的手机路径呈现的是终端窗格：一段长 diff 和最后的确认提示挤在同一块小屏里，仍要按终端的方式找提示、输答案。我们希望手机收到那条具体的工具请求，能展开 diff、核对命令、点「批准一次」；如果用户已经在电脑回答，手机上同一张请求也应随即结束。[herdr 远程连接与终端重连](https://github.com/herdrdev/herdr/blob/e8d7d9705a7a2c89cef4dd42079379f05685af87/docs/preview/website/src/content/docs/persistence-remote.mdx) · [Agent 状态说明](https://github.com/herdrdev/herdr/blob/e8d7d9705a7a2c89cef4dd42079379f05685af87/docs/preview/website/src/content/docs/agents.mdx)

**旁观必须零额外模型轮次。** 发起人在 Paseo 试用中还看到 Agent 反复确认刚写的文件是否出自自己，具体触发原因未经确认。DeskHelm 据此设定可验收的约束：用户打开手机、查看文件变更、断网后重连，都只读取已有事实。运行时没给出作者就显示未知；不向 Agent 追加一轮提问来补齐界面信息。[被动观察约束](../architecture/mobile-native-sessions.md)

## 一次完整的使用

下午在工作站的项目目录运行 `codex`，请它修一个问题。离开工位时，手机显示 Codex 正在工作。它请求执行一条命令，手机展开命令供你核对。你批准一次，电脑上的同一个 Codex 收到决定；坐回工位，可以直接在终端继续。退出托管的 TUI 后，厂商的历史仍在，下次可以用原生 `codex resume` 接着做。这里有三个不同的结果要看清：手机送出了批准、厂商收到了决定、工具执行结束。[Codex 启动与续聊](../decisions/0054-codex-shell-launch.md) · [移动端实测记录](../architecture/mobile-native-sessions.md)

| 用户需要完成的事 | 产品应当怎样表现 |
|---|---|
| 在常用终端开工 | 在电脑启动一次 `deskhelm`。启用 shell 集成后照常启动受支持的 Codex 或 Claude Code；「仅发现」列出尚未接入的终端，点开可查看接手方式。 |
| 从手机或 Web 新建会话 | 在电脑上用 `deskhelm --launch-root work="$HOME/project"` 指定允许浏览的目录。点击「新建会话」，选择工作目录和 Agent，在电脑上打开终端。启动时不自动发送提示词。 |
| 在小屏读和输入 | 安装原生 Android App。正文可读、长代码可在可见区域收起，工作状态贴近输入框。输入文字、发送附件、选模型和强度均按会话能力开放。桌面 Web 使用相同的会话数据，分别为鼠标和触屏安排操作。 |
| 切换到另一台电脑 | 每台电脑首次单独扫码。先选择电脑，再看它自己的会话。未发送的草稿和待确认的操作始终属于原电脑。 |
| 从外网接手 | 工作站主动连接已配置的公网中继，手机经中继到达工作站。配对、撤销和读取会话的权限由工作站掌握。局域网可直接扫码。 |
| 暂时不用 DeskHelm | 关掉 App、网页或公网连接，本机工作继续。重新打开时先同步；厂商负责长期历史，DeskHelm 提供本次连接可证明的近期活动和待处理项。 |

## 第一版的取舍

在工作站运行一次 `deskhelm shell-init --install zsh`（Bash 用 `--install bash`）。打开新终端，运行 `deskhelm`，输入 `0` 收起菜单，再在项目目录照常运行 `codex` 或 `claude`，并保持原终端打开。离开电脑后，在已配对的 Android 应用中选择这条会话。在电脑上重新运行 `deskhelm` 可打开 Web 登录链接或显示手机配对二维码。[Codex 启动与续聊](../decisions/0054-codex-shell-launch.md) · [Claude 前台接入](../decisions/0057-claude-native-terminal-bridge.md) · [公网连接](../../deploy/relay/README.md)

也可以在普通 Linux 终端直接运行 `deskhelm agent claude`。它会启动 Bridge，在当前窗口打开 Claude 原生界面。手机选中这个项目后，双方共用正在运行的 Claude。等该进程退出，再用 `claude --resume <UUID>` 恢复保存的对话。

Claude Code 前台会话空闲时可从 Web 或 Android 发送文字，回到电脑后继续在同一个终端输入。同一条会话应由一个 Claude 进程写入，退出当前进程后再用 `claude --resume <UUID>` 恢复。若 DeskHelm 确认有第二个进程正在写入同一 UUID，会暂停这条会话的远程输入和审批。若会话出现在「仅发现」里，可先复制交接命令，结束当前这一轮并退出 Claude，再在原项目目录运行。停止交接宿主后，可用原 UUID 回到终端。Grok 目前支持发现和显式启动，原生续聊仍待验收。[Claude 前台接入](../decisions/0057-claude-native-terminal-bridge.md) · [Claude 交接规则](../decisions/0056-claude-native-session-handoff.md) · [能力与验收记录](../architecture/native-session-control.md)

桌面入口为桌面管理器、CLI、TUI 快捷入口和可选 Web。语音与未来的实体控制器消费同一份会话状态。自建公网中继已用真机验证，Tailscale 下的 Wi-Fi／蜂窝切换留待单独验收。未来若引入多 Agent 协作，群聊展示由用户发起、指名接收方且可取消的子任务；看见一条消息不会触发下一次调用。[协作边界](../architecture/mobile-native-sessions.md#后续协作插件的边界)

用一次往返判断产品有没有做好：终端开始，手机接手，终端原生恢复，三次操作落在同一条厂商会话；围观、重连和回放增加的模型调用数为零。打开了多少客户端不影响这个结果。

[Android 对话与全局导航](android-operator-ux.md) · [交互原型](android-operator-prototype.html) · [核心架构](../architecture/native-session-control.md)
