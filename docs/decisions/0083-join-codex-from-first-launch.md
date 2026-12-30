# ADR 0083：首次启动即可接入

2026-12-30，已采纳。修订 [ADR 0054](0054-codex-shell-launch.md) 的启用方式和服务前提。

## 背景

首次安装后直接运行 `codex` 只显示「仅发现」，有三个原因：

- `~/.local/bin` 要到下次登录才进入 PATH，启动文件里的 `command -v deskhelm` 静默失败，集成没有加载。
- 集成只在本机服务已运行时接入，先开 `codex` 再开 `deskhelm` 就错过了。
- 安装后第一次启动 Codex 较慢，超过 3 秒的能力探测被当成不支持，且没有提示。

## 决定

- 安装脚本为当前用户的 Bash 或 Zsh 启用集成，设置 `DESKHELM_NO_SHELL_INIT` 可跳过。启动文件按安装路径调用
  `deskhelm`，并在缺少时把 `~/.local/bin` 追加到 PATH 末尾。安装脚本不能改变调用它的终端，因此提示开新终端
  或运行 `exec bash`。登录自启仍需用户主动启用。
- 集成启动 `codex` 或 `claude` 时，本机服务没有运行就启动它。只启动 Bridge 和会话发现，不开放任何网络入口。
  `deskhelm stop` 留下 `discovery.off` 标记，此后不再自动启动，直到用户再次运行 `deskhelm`。
- 能力探测最多等 15 秒。无法接入时说明一句，然后照常运行原生 Codex。
