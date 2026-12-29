<h1 align="center"><img src="bridge/deskhelm_web/assets/icon.svg" alt="" width="36" height="36" align="absmiddle">&nbsp; DeskHelm</h1>

<p align="center"><strong>一个入口，管理不同厂商的编程 Agent。</strong><br>
在电脑上开始工作，离开工位后用手机或浏览器继续同一条会话。</p>

<p align="center">
  <a href="#linux"><img src="docs/images/platform-linux.svg" height="38" alt="Linux"></a>&nbsp;
  <a href="#windows"><img src="docs/images/platform-windows.svg" height="38" alt="Windows 预览版"></a>&nbsp;
  <a href="https://github.com/cuihuir/deskhelm/releases/latest/download/DeskHelm.apk"><img src="docs/images/platform-android.svg" height="38" alt="Android"></a>&nbsp;
  <a href="#连接手机或浏览器"><img src="docs/images/platform-web.svg" height="38" alt="Web"></a>&nbsp;
</p>

<p align="center">
  <a href="https://github.com/cuihuir/deskhelm/releases/latest/download/DeskHelm-Setup.exe"><strong>下载 Windows 版</strong></a> &nbsp;·&nbsp;
  <a href="#linux"><strong>安装 Linux 版</strong></a> &nbsp;·&nbsp;
  <a href="https://github.com/cuihuir/deskhelm/releases/latest/download/DeskHelm.apk"><strong>下载 Android 版</strong></a> &nbsp;·&nbsp;
  <a href="#连接手机或浏览器"><strong>连接与扫码</strong></a> &nbsp;·&nbsp;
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

## DeskHelm 是什么？

DeskHelm 是面向不同厂商编程 Agent 的跨平台会话控制中心。它连接你已经在用的工具，不替代厂商客户端，也不把电脑屏幕搬到手机上。

- **找到任务**：看哪些会话还在工作，哪些在等你决定，哪些只是被发现、还不能接管。
- **接着操作**：在手机上核对命令和代码改动、处理审批、回答问题或发出下一条指令。回到电脑后，原来的会话仍能继续。
- **掌握连接**：Agent 在你的电脑上运行，完整历史和恢复由厂商负责。查看会话、翻阅改动和断线重连不会额外触发模型调用。

## 不在电脑前，也能把事情做完

这些都是真实界面，对话内容是演示。

<table>
  <tr>
    <td width="50%" align="center" valign="top"><img src="docs/images/phone-image.webp" width="320" alt="手机会话中，Codex 的回复里直接显示一张天气应用设计稿。"><br><strong>在手机上看图</strong><br>Agent 生成的设计稿、截图和图表，直接显示在回复里。</td>
    <td width="50%" align="center" valign="top"><img src="docs/images/phone-image-full.webp" width="320" alt="点开后的天气应用设计稿铺满手机屏幕。"><br><strong>点开看大图</strong><br>全屏查看原图，看完直接回复修改意见。</td>
  </tr>
  <tr>
    <td width="50%" align="center" valign="top"><img src="docs/images/phone-approval.webp" width="320" alt="手机上的批准请求，显示命令 git push origin v1.4.0 和「批准一次」「拒绝」按钮。"><br><strong>批准这一步</strong><br>看清命令再点。电脑上先处理了，手机上的请求会自动关闭。</td>
    <td width="50%" align="center" valign="top"><img src="docs/images/phone-subagents.webp" width="320" alt="手机上的子代理页，三个标签分别是检查测试、核对文档和安全审查。"><br><strong>跟进每个子代理</strong><br>左滑查看各自的任务、命令和回复。</td>
  </tr>
</table>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/web-subagents-dark.webp">
    <img src="docs/images/web-subagents-light.webp" width="100%" alt="Web 页面左侧是 Codex、Grok 和 Claude 会话，中间是对话和图片，右侧是三个子代理。">
  </picture><br>
  <sub>Web 上，不同厂商的会话、对话和子代理在同一屏。</sub>
</p>

## 各平台能做什么

**电脑端**运行 Agent，**手机和浏览器**用来查看和操作。

| | <img src="docs/images/platform-linux.svg" height="30" alt="Linux"> | <img src="docs/images/platform-windows.svg" height="30" alt="Windows"><br>预览版 |
| --- | --- | --- |
| 接入的 Agent | 终端里的 Codex、Claude Code、Grok | Codex 桌面应用（ChatGPT） |
| 电脑和手机同时操作同一会话 | ✓ | ✓ |
| 局域网扫码连接 | ✓ | ✓ |
| 通过[自己的网关](#在外面连接)从外网连接 | ✓ | ✓ |
| 从手机或 Web 新建会话 | ✓ | 暂不支持 |
| 管理方式 | 终端菜单，或桌面管理器 | 桌面管理器 |

| 从哪里操作 | 要求 |
| --- | --- |
| <img src="docs/images/platform-android.svg" height="30" alt="Android"> | Android 8.0 及以上，外网连接需 Android 10 及以上。支持通知、图片和附件。 |
| <img src="docs/images/platform-web.svg" height="30" alt="Web"> | 在运行 DeskHelm 的电脑上用浏览器打开，无需安装。 |

[Agent 支持范围](#agent-支持) · [会话如何同步](#会话如何同步)

**规划中，尚未发布**：Claude Desktop 本地 Code 会话和 DeepSeek Harness 桌面端的接入、邀请制官方中继。[产品方向](docs/product/README.md)

## 安装

先装电脑端，再在手机上安装签名版 [DeskHelm.apk](https://github.com/cuihuir/deskhelm/releases/latest/download/DeskHelm.apk)（Android 8.0 及以上，外网连接需 Android 10 及以上）。[全部文件与校验值](https://github.com/cuihuir/deskhelm/releases/latest) · [Android 安装说明](android/README.md#install-the-release)

### Windows

需要 64 位 Windows 10 或更高版本和 Codex 桌面应用。目前只在 Windows 11 上实测。

1. 运行 [DeskHelm-Setup.exe](https://github.com/cuihuir/deskhelm/releases/latest/download/DeskHelm-Setup.exe)，不需要管理员权限。它没有代码签名，Windows 可能提示未知发布者，请先核对发布页的 SHA-256。
2. 打开 DeskHelm，跟着概览页的按钮操作：启动连接服务、允许局域网连接、接入 Codex。允许局域网时，Windows 会请求一次管理员许可。
3. 完全退出 Codex 再重新打开，打开一个会话。
4. 在「连接」页点「配对手机」，用 App 扫码。

接入只设置当前用户的 `CODEX_CLI_PATH`，不改动 Codex，可随时在设置中关闭。Codex 更新可能使接入失效，关闭接入后它会恢复原来的启动方式。

### Linux

```sh
curl -fsSL https://github.com/cuihuir/deskhelm/releases/latest/download/install.sh | bash
```

程序安装在当前用户的 `~/.local/bin`。从源码安装时，在仓库根目录运行 `bash install.sh`。装好后运行 `deskhelm`，它会启动本机服务并打开[连接菜单](#连接手机或浏览器)，输入 `2` 即可扫码。WSL 按 Linux 使用。

### 桌面管理器

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/desktop-dark.webp">
    <img src="docs/images/desktop-light.webp" width="720" alt="DeskHelm 桌面管理器概览：本机服务、本机 Web、局域网、公网网关、会话和已配对设备。">
  </picture><br>
  <sub>示例数据。可在设置中选择亮色、暗色或跟随系统。</sub>
</p>

用图形界面启动服务、配对手机、连接网关、查看会话列表和暂停远程访问。关闭窗口后留在托盘，手机仍可连接。Windows 安装包已包含它。Linux 上可以另外安装，与终端菜单共用同一套设置，下载 [DeskHelm-linux-x86_64.tar.gz](https://github.com/cuihuir/deskhelm/releases/latest/download/DeskHelm-linux-x86_64.tar.gz) 后运行：

```sh
tar -xzf DeskHelm-linux-x86_64.tar.gz
DeskHelm/deskhelm-desktop --install
```

### 更新

- **Windows**：管理器每 12 小时检查新版本，点「更新」后自动安装并重新打开，不会中断 Codex。0.13.0 需手动安装一次新版。
- **Linux**：重新执行安装命令，等任务结束后重启电脑，再运行 `deskhelm` 并刷新浏览器。桌面管理器需重新下载安装。
- **Android**：每 12 小时检查，校验后提示原地安装。可在「设置 → 关于 DeskHelm」手动检查或关闭。[更新说明](android/README.md#automatic-updates)

### 试用 Web 演示

在 Linux 的一个终端运行 `deskhelm simulate`，另一个运行 `deskhelm`。打开总览里的 Web 链接，选中演示会话，发送 `approve`，即可核对模拟命令、批准并看到结果。这个演示无需 Agent 账号。

### Linux 登录自启

运行 `deskhelm init`，输入 `1` 启用、`2` 关闭，或直接回车保持原设置，默认不开启。自启只启动本机服务和会话发现，不会开放 Web、局域网或外网连接，需要时再运行 `deskhelm`。没有 systemd 时可手动运行 `deskhelm --background`。

## 接入自己的会话

Windows 上接入 Codex 后，在桌面应用里打开的会话会自动出现在手机上。下面是 Linux 终端的用法。

先安装相应厂商的 CLI，然后启用一次 Shell 集成。Bash 用户把 `zsh` 改成 `bash`。

```sh
deskhelm shell-init --install zsh
```

打开新终端，进入项目目录，运行 `deskhelm`，输入 `0` 收起菜单，再启动 Codex 或 Claude。

```sh
codex
```

本机服务已运行时，在启用集成的终端直接输入 `codex` 或 `claude` 即可。Codex 也支持 `codex -m 模型名` 以及通过 `codex resume` 选择受支持的会话。[Codex 终端接入](docs/decisions/0054-codex-shell-launch.md)

Claude Code 也可以在普通终端直接用 `deskhelm agent claude` 启动。保持前台终端开启，在手机上选中项目，两边就能操作同一个 Claude 进程。退出该进程后，在原项目目录运行 `claude --resume <UUID>` 可以恢复原对话。[Claude 终端接入](docs/decisions/0057-claude-native-terminal-bridge.md)

## 连接手机或浏览器

**使用桌面管理器时，打开「连接」页点「配对手机」即可。** 在 Linux 终端里，第一次启动、找回菜单和重新显示二维码都是同一条命令。

```sh
deskhelm
```

如果 Agent 正在运行，请另开一个终端。每次运行都会先检查 Bridge 和会话发现，缺少哪个就启动哪个。若提示选择网络，输入与手机在同一局域网的电脑地址编号，再按回车。DeskHelm 会记住选择。再次运行时，菜单会转到当前终端，原来的连接和端口保持不变。

| 想做什么 | 在「连接管理」输入编号并回车 |
| --- | --- |
| 电脑浏览器登录 | `1` 回到 Web 总览，用这台电脑的浏览器打开完整登录链接。 |
| 手机连同一 Wi-Fi | `2` 显示局域网二维码。在 Android App 点「扫描配对二维码」。 |
| 手机从外网连接 | `3` 显示公网二维码。需先[准备网关](#在外面连接)。 |
| 临时断开所有手机 | `8` 暂停或恢复远程访问，配对会保留。 |
| 允许手机或 Web 新建会话 | `7` 在电脑上选择并确认工作目录。 |
| 收起菜单，继续连接 | `0` 收起总览或二维码。也可以直接关闭这个终端窗口。 |
| 停止连接服务 | `q` 停止 Web、局域网和公网中继连接。Bridge、会话发现和 Agent 会话继续运行。 |

单独停止会话发现可运行 `deskhelm stop`。下次打开连接管理时会自动恢复。

**Web、局域网和已配置的公网中继可以同时使用。** 切换页面只会作废上一张未使用的二维码。二维码两分钟内有效，显示「已过期」或「已失效」时按回车或输入 `6` 刷新。扫码困难时输入 `4` 显示配对链接，在 App 里点「粘贴配对码」。输入 `5` 可管理已配对设备。请勿分享登录链接、二维码或配对链接。

每台电脑首次连接时单独扫码。同一地址和端口恢复服务后，已配对手机可直接重连。[切换电脑和草稿](android/README.md#browse-sessions-and-switch-computers)

### 在外面连接

<p align="center"><strong>手机</strong> &nbsp;—加密→&nbsp; <strong>你的网关</strong> &nbsp;←加密—&nbsp; <strong>你的电脑</strong></p>

手机和电脑不在同一网络时，都连到你自己的一台公网 Linux 服务器，由它转发。会话内容在手机和电脑之间加密，服务器只能看到连接时间和流量。DeskHelm 目前不提供公共服务器。

1. **部署网关**。在 Linux 电脑上运行 `deskhelm relay setup USER@服务器IP`，并在服务器防火墙放行提示的端口。[部署说明](deploy/relay/README.md)
2. **连接电脑**。这台 Linux 电脑运行 `deskhelm`，输入 `3` 启用网关。要连接 Windows 电脑，先在这台 Linux 上生成邀请，再粘贴到 Windows 管理器的「公网网关」里：

   ```sh
   deskhelm relay invite USER@服务器IP --port 28769
   ```

3. **配对手机**。选择这个网关，用手机扫码。

每台电脑使用不同的端口，并在防火墙放行。邀请含有私钥，等同于密码，只给一台电脑使用。

### 手机通知

<p align="center"><img src="docs/images/phone-notification.webp" width="420" alt="Android 通知：等待批准，审批 git push origin v1.4.1，带「批准一次」和「拒绝」按钮。"></p>

在 App 的「设置 → 通知」中打开「会话通知」。等待批准、有提问或一轮结束时会提醒，可直接在通知上批准或拒绝，锁屏只显示状态。默认关闭。部分手机会限制后台应用，按设置里的图示放开即可。[通知说明](docs/decisions/0076-session-notifications.md)

### 从手机或 Web 新建会话

这项功能目前只支持 Linux 电脑。


1. 在 Linux 桌面安装 Kitty 和要使用的 Agent。运行 `deskhelm`，在总览输入 `7`。默认不开放任何目录。
2. 如果项目放在 `~/project`，输入 `1` 选中它，再输入 `1` 确认。其他位置输入 `2`，按编号逐层浏览，选择当前目录后确认。第一个根目录在客户端显示为 `work`。
3. 在手机顶栏或 Web 侧栏点「新建会话」，进入 `work` 并选择具体项目。手机上点「使用当前目录」。选择 Agent，点「创建会话」，打开后再发第一条消息。

**授权会立即生效并保存在这台电脑上。** 所有已启用入口的已认证用户都能浏览这些目录和子目录、在其中启动 Agent，包括通过公网中继连接的用户。再次进入 `7` 可以添加其他目录，或输入已授权目录的编号并确认移除。移除不会关闭已有会话。[目录权限与启动限制](docs/decisions/0061-operator-directory-browser.md)

### Claude Code 的访问权限

在已授权目录通过 Web 或 App 新建 Claude 时，默认使用「默认审批」，不是只读沙箱。在支持的版本上，可在创建时或会话空闲、没有待处理请求和排队消息时，在输入框旁选择「完全访问」并确认。等 Claude 确认后再发送消息。切回「默认审批」只影响后续操作，断开连接不会自动恢复审批。

所有已认证操作者（包括中继用户）都能为支持切换的受管会话开启完全访问，无需另行授权启动目录。Claude 可免审批执行命令、联网和修改目录外文件。普通前台终端和仅发现的会话不提供切换。[Claude 权限规则](docs/decisions/0071-claude-thread-access.md)

### 切换当前 Codex 会话的权限

在 Web 或 App 输入框旁点当前权限，可选择「只读」「工作区写入」或「完全访问」。前两档按需审批，完全访问需再次确认。会话须空闲，没有待处理请求或排队消息。等界面显示新权限后再发送下一条消息。无需用 `--yolo` 重启，也不会修改 Codex 默认配置。

**已有会话不需要新建目录授权。** 所有已认证操作者（包括公网中继）都可为支持切换的会话开启完全访问，允许免审批执行命令、联网和修改工作区外文件。仅发现、未验证或自定义策略的会话不提供切换。权限未知时请回到电脑核对。[切换规则](docs/decisions/0070-codex-thread-access.md)

### 为新建的 Codex 会话选择访问权限

只要已授权工作目录，Web 和 App 就会自动提供权限选择，不需要额外的启动参数。每次新建默认使用只读沙箱，按需审批。

在 Web 或 App 的「新建会话」中选择 Codex，在「访问权限」中选「完全访问」，创建时再次确认。此模式使用原生 `--yolo`，**所有已启用入口的已认证用户都能选择，包括公网中继用户**。Codex 可以用当前系统账号的权限联网、执行命令、修改工作目录以外的文件，无需逐次批准。新建操作不会改变已有会话，下次新建仍默认按需审批。[访问权限说明](docs/decisions/0069-codex-launch-access.md)

### 找不到二维码或端口已占用（Linux）

- **找不到窗口**。在任意终端重新运行 `deskhelm`，输入 `2` 或 `3`。收起菜单后服务继续运行。电脑重启后，再运行同一条命令即可启动。
- **端口被其他程序占用**。总览会指出哪个入口失败，其他可用入口照常工作。要换端口，先用 `q` 停止当前连接服务，再运行 `deskhelm --web-port 8876 --lan-port 8877`。默认 Web 端口是 `8766`，局域网端口是 `8767`。更改局域网地址或端口后需要重新扫码。
- **没有可用的局域网地址**。确认电脑和手机在同一网络，启动时加 `--host 192.168.1.20`，把示例地址换成电脑的 Wi-Fi 或以太网 IPv4。

<details>
<summary>只用本地连接，或只为这次启动指定目录</summary>

输入 `3` 可查看全部公网网关，逐个启用、停用或配对。选择会保存，以后运行 `deskhelm` 时自动连接已启用的网关。启动时加 `--no-relay` 则本次都不连接。只用电脑浏览器时加 `--no-lan --no-relay`。已运行的服务不会因再次打开菜单而更改参数，换参数前先用 `q` 停止。

```sh
deskhelm --no-relay --launch-root work="$HOME/project"
```

显式指定目录会在本次运行中替代已保存的授权。可多次指定 `--launch-root`。只允许在一个目录启动时用 `--launch-project demo="$HOME/project/demo"`。如需为不同入口分别授权，可单独运行 `deskhelm web`、`deskhelm pair` 或 `deskhelm link`。[命令参考](bridge/README.md)

</details>

## 会话如何同步

<p align="center">
  <img src="docs/images/session-travel-zh.svg" width="720" alt="原生 Agent 请求运行测试。DeskHelm 将请求送到 Android 和 Web。手机上的「仅批准一次」沿原路返回，同一个 Agent 执行测试，并把结果同步到两端。">
</p>

会话宿主把 Agent 的工具请求交给本机 Bridge。手机和 Web 看到的是同一项待批准操作。在终端先回答，其他屏幕上的请求也会关闭。本机的 TUI 仪表盘直接从 Bridge 读取状态。

Bridge 在内存里暂存近期活动。可恢复的完整对话由厂商保存，下次在终端仍用它原本的恢复命令。[架构与会话归属](docs/architecture/native-session-control.md)

## Agent 支持

| Agent | 在 Android 或 Web 上可以做什么 |
| --- | --- |
| **Codex（Alpha）** | Linux 终端和 Windows 桌面应用。发消息、看 diff、回答受支持的批准请求和提问。会话支持时，还可以传文件或照片，以及切换模型和推理强度。 |
| **Claude Code** | 发文字、回答提问、处理一次性权限请求和中断当前轮次。空闲时还能切换模型和推理强度，Claude 会把选择保存为新会话的默认设置。前台终端会话也能接收文件和照片，Claude 读取时可能请求授权。斜杠命令仍在电脑上操作。 |
| **Grok CLI（实验性）** | 通过 `deskhelm agent grok` 使用 ACP 适配器。同一会话的原生恢复仍待验证。 |

**子代理**：Claude 和 Codex 派出子代理时，点输入框上方的数量或左滑，可查看各自的回复和命令。这里只能查看。[子代理显示](docs/decisions/0074-subagent-view.md)

**图片**：手机和 Web 会自动显示会话图片，以及回复中引用的项目内图片，点开可放大。单张不超过 8 MiB，只在近期记录中可用。外部图片需点击才会加载。[图片处理规则](docs/decisions/0065-session-images.md)

Claude 调用 `AskUserQuestion` 时，打开对应会话，在「Agent 在提问」卡片里逐题作答。标有「可多选」的题可以勾选多项，也可以填写「其他回答」。点一次「提交回答」，Claude 就会继续这一轮。在电脑终端回答后，手机和 Web 上的表单也会关闭。[提问与回答](docs/decisions/0063-claude-operator-questions.md)

Agent 工作时发出的消息会排队，等这一轮结束后发送。Codex 和 Claude Code 还可以点“立即发送”，把消息加入正在进行的这一轮；Claude Code 会在下一步工具执行完后读到。排队中的消息可以撤回，撤回后文字回到输入框。会话启动期间发出的消息也会先排队。如果 Agent 提了问题但没有停下来等回答，当前又没有任务在执行，消息会直接发送。[排队消息的工作方式](docs/decisions/0059-queued-prompts-and-send-now.md)

**显示「正在重连」怎么办？** 保持原终端打开，等待连接恢复。此时手机和 Web 暂停发送，原 Bridge 在断线后最多保留两分钟的近期消息。确认是同一个会话后会自动恢复控制。Bridge 重启会清空这些内存记录。若上一条消息的发送结果不明，请先在终端确认，避免重复发送。

**为什么会话显示「仅发现」？** 这只出现在 Linux 上。先在电脑上运行 `deskhelm`，再在[启用了 Shell 集成的终端](#接入自己的会话)启动 `codex` 或 `claude`，新会话就能在手机和 Web 上交互。已经独立运行的会话不会自动接入。想继续原来的 Claude 对话，可在对应条目展开「如何继续原对话？」。[Claude 手动交接](docs/decisions/0056-claude-native-session-handoff.md)

## 扩展设计

公开插件接口仍在设计中。除了 Pi 这样的 Agent 适配器，我们也为只读批准收件箱、需要明确点名的群聊机器人，以及工作站上的语音和硬件控制保留扩展空间。[扩展设计](docs/product/README.md) · [现有适配器](adapters/README.md) · [协议](protocol/deskhelm-v2.md)

## 许可证

DeskHelm 采用 [MIT 许可证](LICENSE)。
