<h1 align="center"><img src="bridge/deskhelm_web/assets/icon.svg" alt="" width="36" height="36" align="absmiddle">&nbsp; DeskHelm</h1>

<p align="center"><strong>离开电脑，编程 Agent 仍在手边。</strong><br>
在电脑上开始，用手机或浏览器继续同一条会话。</p>

<p align="center">
  <a href="#windows"><img src="docs/images/platform-windows.svg" height="38" alt="Windows 预览版"></a>&nbsp;
  <a href="#linux"><img src="docs/images/platform-linux.svg" height="38" alt="Linux"></a>&nbsp;
  <a href="https://github.com/cuihuir/deskhelm/releases/download/v0.16.0/DeskHelm-0.16.0-android.apk"><img src="docs/images/platform-android.svg" height="38" alt="Android"></a>&nbsp;
  <a href="#连接"><img src="docs/images/platform-web.svg" height="38" alt="Web"></a>
</p>

<p align="center"><a href="#开始使用">开始使用</a> &nbsp;·&nbsp; <a href="docs/guide.zh-CN.md">使用指南</a> &nbsp;·&nbsp; <a href="https://github.com/cuihuir/deskhelm/releases/latest">全部下载</a> &nbsp;·&nbsp; <a href="README.md">English</a></p>

<p align="center">
  <picture>
    <source media="(max-width: 600px)" srcset="docs/images/readme-deskhelm-mobile.webp">
    <img src="docs/images/readme-deskhelm.webp" width="100%" alt="桌面浏览器和 Android 原生 App 显示同一段 Codex 对话，以及回复里的 format_duration 函数。">
  </picture>
</p>

DeskHelm 接入你已经在用的 Codex、Claude Code 和 Grok 会话。它不替代这些工具，也不是把电脑屏幕搬到手机上。

- **同一条会话**：在电脑上开始，用手机接着做，回来后仍在原来的终端或桌面应用里继续。
- **在你的电脑上运行**：Agent 和完整历史仍由厂商工具管理。查看会话和断线重连不会触发模型调用。
- **加密连到手机**：在局域网扫码配对，或通过自己部署的网关从外网连接。

## 看看效果

<p align="center">
  <picture>
    <source media="(max-width: 600px)" srcset="docs/images/readme-images-zh-mobile.webp">
    <img src="docs/images/readme-images-zh.webp" width="100%" alt="两部手机：Codex 回复里的天气应用设计稿，以及点开后的全屏大图。">
  </picture>
</p>

<p align="center">
  <picture>
    <source media="(max-width: 600px)" srcset="docs/images/readme-approval-zh-mobile.webp">
    <img src="docs/images/readme-approval-zh.webp" width="100%" alt="手机上等待批准 git push origin v1.4.0，同一请求也显示为带「批准一次」和「拒绝」按钮的 Android 通知。">
  </picture>
</p>

<p align="center">
  <picture>
    <source media="(max-width: 600px)" srcset="docs/images/readme-subagents-zh-mobile.webp">
    <img src="docs/images/readme-subagents-zh.webp" width="100%" alt="Web 页面和手机同时显示三个子代理：检查测试、核对文档和安全审查。">
  </picture>
</p>

<p align="center">均为真实界面，对话内容是演示。各端界面支持简体中文和英文。</p>

## 开始使用

先在运行 Agent 的电脑上安装，再连接手机。

### Windows

预览版，支持 Codex 桌面应用。需要 64 位 Windows 10 或更高版本，目前只在 Windows 11 上实测。

1. 运行 [DeskHelm-0.16.0-windows-x64-setup.exe](https://github.com/cuihuir/deskhelm/releases/download/v0.16.0/DeskHelm-0.16.0-windows-x64-setup.exe)。它还没有代码签名，Windows 可能弹出提醒，请先核对[发布页](https://github.com/cuihuir/deskhelm/releases/latest)的 SHA-256。
2. 打开 DeskHelm，跟着概览页的按钮操作，直到接入 Codex。
3. 完全退出 Codex，再重新打开。

### Linux

下载 [DeskHelm-0.16.0-linux-x86_64.AppImage](https://github.com/cuihuir/deskhelm/releases/download/v0.16.0/DeskHelm-0.16.0-linux-x86_64.AppImage)，允许它作为程序运行（在文件属性里勾选，或用 `chmod +x`），然后打开。它会为当前用户安装 DeskHelm、加入应用菜单，并打开桌面管理器。支持 Fedora、Debian 12、Ubuntu 22.04 及以上。

没有桌面环境，或习惯用命令时：

```sh
curl -fsSL https://github.com/cuihuir/deskhelm/releases/latest/download/install.sh | bash
```

在项目目录打开新终端，照常启动 `codex` 或 `claude`。要连接手机或浏览器时，在另一个终端运行 `deskhelm`。

### 连接

1. 在手机上安装 [DeskHelm-0.16.0-android.apk](https://github.com/cuihuir/deskhelm/releases/download/v0.16.0/DeskHelm-0.16.0-android.apk)。
2. 显示配对码：Windows 打开「连接 → 配对手机」，Linux 运行 `deskhelm` 后输入 `2`。
3. 让手机和电脑处于同一网络，用 App 扫码。

想用这台电脑的浏览器，打开 DeskHelm 显示的 Web 链接即可。不在同一网络时，可以[部署自己的网关](docs/guide.zh-CN.md#在外面连接)。

<p align="center">
  <picture>
    <source media="(max-width: 600px)" srcset="docs/images/readme-manager-zh-mobile.webp">
    <img src="docs/images/readme-manager-zh.webp" width="100%" alt="DeskHelm 桌面管理器概览：本机服务、本机 Web、局域网、公网网关、会话和已配对设备。">
  </picture>
</p>

<p align="center">Windows 安装包自带桌面管理器，<a href="docs/guide.zh-CN.md#桌面管理器">Linux 可选装</a>。图中为示例数据。</p>

## 支持范围

| | Linux | Windows 预览版 |
| --- | --- | --- |
| **Agent** | Codex、Claude Code、Grok（实验性） | Codex 桌面应用 |
| **与手机共用同一条会话** | ✓ | ✓ |
| **局域网和自建网关** | ✓ | ✓ |
| **从手机或 Web 新建会话** | ✓ | 暂不支持 |

手机需要 Android 8.0 及以上，通过网关连接需 Android 10 及以上。各 Agent 能做的操作有所不同，见 [Agent 支持](docs/guide.zh-CN.md#agent-支持)。

规划中：Claude Desktop、DeepSeek Harness 和邀请制官方中继。[产品方向](docs/product/README.md)

## 工作方式

<p align="center">
  <img src="docs/images/session-travel-zh.svg" width="720" alt="原生 Agent 请求运行测试。DeskHelm 将请求送到 Android 和 Web。手机上的「仅批准一次」沿原路返回，同一个 Agent 执行测试，并把结果同步到两端。">
</p>

电脑上的本机服务在 Agent 和各个屏幕之间传递请求与回答。在任意一处处理后，其他屏幕上的请求会一起关闭。它只在内存里保留近期活动。[架构说明](docs/architecture/native-session-control.md)

## 更多文档

- **使用**：[使用指南](docs/guide.zh-CN.md) · [Android App](android/README.md) · [部署网关](deploy/relay/README.md)
- **访问权限**：[Codex](docs/guide.zh-CN.md#切换当前-codex-会话的权限) · [Claude Code](docs/guide.zh-CN.md#claude-code-的访问权限) · [工作目录](docs/guide.zh-CN.md#从手机或-web-新建会话)
- **开发**：[协议](protocol/deskhelm-v2.md) · [适配器](adapters/README.md) · [命令行](bridge/README.md)

已配对的设备都能操作你的 Agent，请勿分享配对码和登录链接。

## 许可证

[MIT](LICENSE)
