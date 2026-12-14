<h1 align="center"><img src="bridge/deskhelm_web/assets/icon.svg" alt="" width="36" height="36" align="absmiddle">&nbsp; DeskHelm</h1>

<p align="center"><strong>在手机上，接着用终端里的 Codex 或 Claude Code。</strong><br>
Agent 跑在你的 Linux 工作站。拿起手机或打开浏览器，就能接手同一条会话。</p>

<p align="center">
  <a href="#安装与试用"><strong>安装 Linux 版</strong></a> &nbsp;·&nbsp;
  <a href="https://github.com/cuihuir/deskhelm/releases/latest/download/DeskHelm.apk"><strong>下载 Android 版</strong></a> &nbsp;·&nbsp;
  <a href="#试用-web-演示">试用演示</a> &nbsp;·&nbsp;
  <a href="README.md">English</a>
</p>

<p align="center">
  <picture>
    <source media="(max-width: 600px)" srcset="docs/images/readme-deskhelm-mobile.webp">
    <img src="docs/images/readme-deskhelm.webp" width="100%" alt="桌面浏览器和 Android 原生 App 显示同一段 Codex 对话，以及回复里的 format_duration 函数。">
  </picture><br>
  <sub>同一段脚本演示对话，分别截自桌面浏览器和 Android 真机。</sub>
</p>

离开工位前，你让 Agent 跑测试。它需要批准时，拿起手机就能核对命令、批准一次、读到结果。回到键盘前，可以在原来的终端接着问。退出以后，原生 CLI 仍能恢复这段对话。打开页面、查看 diff、断线重连都不会额外触发模型调用。

## 安装与试用

在 Linux 工作站运行以下命令。安装位置是当前用户的 `~/.local/bin`。

```sh
curl -fsSL https://github.com/cuihuir/deskhelm/releases/latest/download/install.sh | bash
```

手机安装签名版 **DeskHelm.apk**，支持 Android 8.0 及以上。从使用其他签名的测试版换到发布版后，需要重新扫码配对。[发布包与校验值](https://github.com/cuihuir/deskhelm/releases/latest) · [Android 安装说明](android/README.md#install-the-release)

## 接入自己的会话

先安装相应厂商的 CLI，然后启用一次 Shell 集成。Bash 用户把 `zsh` 改成 `bash`。

```sh
deskhelm shell-init --install zsh
```

打开新终端，进入项目目录，启动 DeskHelm 和 Codex。

```sh
deskhelm
codex
```

`deskhelm` 启动本机 Bridge 和会话发现服务后便返回。之后在已启用集成的终端直接输入 `codex` 或 `claude` 即可。Codex 也支持 `codex -m 模型名` 以及通过 `codex resume` 选择受支持的会话。[Codex 终端接入](docs/decisions/0054-codex-shell-launch.md)

Claude Code 也可以在普通终端直接用 `deskhelm agent claude` 启动。保持前台终端开启，在手机上选中项目，两边就能操作同一个 Claude 进程。退出该进程后，在原项目目录运行 `claude --resume <UUID>` 可以恢复原对话。[Claude 终端接入](docs/decisions/0057-claude-native-terminal-bridge.md)

## 连接手机或浏览器

- **同一 Wi-Fi**。在工作站另开终端运行 `deskhelm pair`，用 Android App 扫一次性二维码。使用期间保持配对终端开启。
- **从外网连接**。配置好自建中继后，在工作站运行 `deskhelm relay`，用 App 扫码。这条路径需要 Android 10 或更新版本。手机使用配对时获得的指纹校验工作站证书，两端之间的会话内容始终加密。中继能看到连接时间和流量大小。[中继配置与信任边界](deploy/relay/README.md)
- **在浏览器里**。运行 `deskhelm web`，打开它打印的登录链接。想在本机终端查看各会话状态，可运行 `deskhelm dashboard`。

每台电脑首次连接都要单独扫码。之后在 App 里切换电脑，就能看到那台机器的会话和暂存在手机上的草稿。[Android 多电脑配对](android/README.md#browse-sessions-and-switch-computers)

### 从手机或 Web 新建会话

在 Linux 桌面上用一条命令启动本机 Web、局域网配对和已配置的公网中继。以下示例假设项目放在 `~/project`，电脑已安装 Kitty 和相应的 Agent。

```sh
deskhelm serve --launch-root work="$HOME/project"
```

首次遇到多个网络地址时，选择和手机同一网络的地址，之后会记住。保持这个终端开启。浏览器打开显示的链接。手机配对时在终端输入 `2`（局域网）或 `3`（公网）再回车。`1` 回到 Web 总览，`q` 退出。若已有单独运行的入口，先退出对应的旧命令，Agent 终端可保留。

**这些目录对所有启用入口的已认证用户开放，包括已配置的公网中继。** 只在本地使用时加 `--no-relay`。重复指定 `--launch-root` 可开放多个根目录。只开放一个目录且不允许浏览其下级时，用 `--launch-project`。不指定目录时关闭新建功能。需要为各入口分别授权时，仍可单独运行 `web`、`pair` 或 `link`。

在手机顶栏或 Web 侧栏点「新建会话」，从 `work` 逐层进入工作目录。手机点「使用当前目录」。选好 Agent 后点「创建会话」，等新会话打开再发第一条消息。[目录权限与启动限制](docs/decisions/0061-operator-directory-browser.md)

## 会话如何同步

<p align="center">
  <img src="docs/images/session-travel-zh.svg" width="720" alt="原生 Agent 请求运行测试。DeskHelm 将请求送到 Android 和 Web。手机上的「仅批准一次」沿原路返回，同一个 Agent 执行测试，并把结果同步到两端。">
</p>

会话宿主把 Agent 的工具请求交给本机 Bridge。手机和 Web 看到的是同一项待批准操作。在终端先回答，其他屏幕上的请求也会关闭。本机的 TUI 仪表盘直接从 Bridge 读取状态。

Bridge 在内存里暂存近期活动。可恢复的完整对话由厂商保存，下次在终端仍用它原本的恢复命令。[架构与会话归属](docs/architecture/native-session-control.md)

## Agent 支持

| Agent | 在 Android 或 Web 上可以做什么 |
| --- | --- |
| **Codex（Alpha）** | 发消息、看 diff、回答受支持的批准请求和提问。会话支持时，还可以传文件或照片，以及切换模型和推理强度。 |
| **Claude Code** | 发文字，对受支持的权限请求批准一次，也可以中断正在进行的一轮。空闲时还能切换模型和推理强度；与终端里的 `/model`、`/effort` 一样，Claude 会把选择保存为新会话的默认设置。斜杠命令、附件和交互提问在原生终端操作。 |
| **Grok CLI（实验性）** | 通过 `deskhelm agent grok` 使用 ACP 适配器。同一会话的原生恢复仍待验证。 |

Agent 工作时发出的消息会排队，等这一轮结束后发送。Codex 和 Claude Code 还可以点“立即发送”，把消息加入正在进行的这一轮；Claude Code 会在下一步工具执行完后读到。排队中的消息可以撤回，撤回后文字回到输入框。[排队消息的工作方式](docs/decisions/0059-queued-prompts-and-send-now.md)

独立启动的终端可能出现在默认折叠的「仅查看的会话」中。若要接手其中的 Claude 会话，可从列表复制交接命令，退出原进程后在原项目目录执行。[已验证的操作](docs/architecture/mobile-native-sessions.md) · [Claude 手动交接](docs/decisions/0056-claude-native-session-handoff.md)

## 试用 Web 演示

在一个终端运行 `deskhelm simulate`，另一个运行 `deskhelm web`。打开浏览器链接，选中演示会话，发送 `approve`，即可核对模拟命令、批准并看到结果。这个演示无需 Agent 账号。

## 为什么做 DeskHelm

我们试用 Paseo 时，导入的会话很难稳定地回到厂商 CLI 接着用。在我们试过的 herdr 手机终端视图里，一段长 diff 很容易把批准提示挤出屏幕。我们想保留桌上熟悉的终端，同时也希望在手机上读得清改动、点得到批准。[产品定位与试用记录](docs/product/README.md#为什么还需要-deskhelm)

公开插件接口仍在设计中。除了 Pi 这样的 Agent 适配器，我们也为只读批准收件箱、需要明确点名的群聊机器人，以及工作站上的语音和硬件控制保留扩展空间。[扩展设计](docs/product/README.md) · [现有适配器](adapters/README.md) · [协议](protocol/deskhelm-v2.md)
