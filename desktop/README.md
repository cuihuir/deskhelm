# DeskHelm 桌面管理器

不用终端管理 DeskHelm 的连接服务：启动和停止、配对和撤销手机、开关公网网关、授权工作目录、查看会话列表。
它不是聊天界面。关闭窗口后手机仍可连接。设计见 [ADR 0077](../docs/decisions/0077-desktop-manager.md)。

| 平台 | 状态 |
| --- | --- |
| Linux | 可用，需要已安装同版本的 DeskHelm |
| Windows | 仅在 Wine 中验证，安装包未完成。不含公网网关、目录授权、新建会话和终端发现（ADR 0079） |

界面有简体中文和 English，在**设置**的语言中选择，默认跟随系统：中文区域显示中文，其他显示英文
（[ADR 0082](../docs/decisions/0082-interface-languages.md)）。

## 构建

需要 Go 1.26、C 编译器和图形开发包。

```bash
# Fedora
sudo dnf install gcc mesa-libGL-devel libX11-devel libXcursor-devel libXrandr-devel \
  libXinerama-devel libXi-devel libXxf86vm-devel wayland-devel libxkbcommon-devel
# Debian / Ubuntu（未实测）
sudo apt install gcc libgl1-mesa-dev xorg-dev libwayland-dev libxkbcommon-dev

cd desktop
go build -o build/deskhelm-desktop .
```

交叉编译 Windows 版需要 MinGW（Fedora 包名 `mingw64-gcc`）：

```bash
CGO_ENABLED=1 GOOS=windows GOARCH=amd64 CC=x86_64-w64-mingw32-gcc \
  go build -ldflags -H=windowsgui -o build/deskhelm-desktop.exe .
```

Windows 的局域网证书由 `deskhelm-cert` 生成，只用标准库，不需要 C 编译器：

```bash
GOOS=windows GOARCH=amd64 go build -o build/deskhelm-cert.exe ./cmd/deskhelm-cert
```

中文使用系统字体。Linux 若显示方块，请安装中文字体，例如 `google-noto-sans-cjk-vf-fonts`。

## 运行

```bash
build/deskhelm-desktop
```

程序先找 `~/.local/bin/deskhelm`，再找 `PATH`。`--deskhelm` 指定其他命令，`--socket` 指定其他 Bridge 的
绝对路径。

关闭窗口后管理器留在托盘，可从托盘重新打开、打开本机 Web、暂停或恢复远程访问，或退出。桌面没有托盘时，关闭窗口即退出管理器。
两种情况下连接服务都继续运行。GNOME 需要 AppIndicator 扩展才有托盘。同一个 Bridge 只运行一个管理器，
再次启动会显示已有窗口。

Windows 上程序使用自身目录下的 `python\python.exe` 和 `deskhelm-cert.exe`。
`--deskhelm` 或 `DESKHELM_PYTHON` 指定其他解释器，`DESKHELM_CERT` 指定其他证书工具。
**设置**中的登录时启动只写当前用户 Run 项里自己的值，以 `--background` 启动到托盘，不启动连接服务。

若提示连接服务是旧版本，在终端运行 `deskhelm`，输入 `q` 停止后重新启动。

### 添加到应用菜单（Linux）

```bash
build/deskhelm-desktop --install     # 重复执行即更新
~/.local/bin/deskhelm-desktop --uninstall
```

只写入当前用户的 `~/.local/bin/deskhelm-desktop`、菜单项和图标，不覆盖其他来源的同名文件。更新后需退出
正在运行的管理器再打开。卸载不改动设置和连接服务。

## 测试

```bash
go vet ./...
go test ./...
cd .. && uv run --locked python -m unittest tests.test_serve_manage tests.test_serve tests.test_serve_reopen \
  tests.test_serve_endpoint
```

`GOOS=windows` 的 `go vet ./...` 需要与交叉编译相同的 `CGO_ENABLED` 和 `CC`。
界面测试使用 Fyne 的测试驱动，不打开窗口。检查真实窗口时使用 Xvfb，并把 `HOME`、`XDG_CONFIG_HOME`、
`XDG_STATE_HOME` 和 `XDG_RUNTIME_DIR` 指向临时目录，避免接触正在使用的 DeskHelm。

## Codex Desktop 代理

`cmd/deskhelm-codex` 是独立的小程序，不依赖 Fyne（ADR 0079）。桌面应用经 `CODEX_CLI_PATH` 启动它，它启动
应用自带的 `codex.exe` 并原样透传 stdio，同时把线程和审批分给本机的
`python -m deskhelm_codex_adapter.desktop_host`。宿主不在或出错时应用照常工作。

```bash
go test ./cmd/deskhelm-codex
GOOS=windows GOARCH=amd64 CGO_ENABLED=0 go build ./cmd/deskhelm-codex
cd .. && uv run --locked python -m unittest tests.test_codex_desktop_host
```

测试用一个假的 codex 进程，数据均为合成。真实程序的位置取 `DESKHELM_CODEX`，否则取父进程映像旁的
`resources/codex.exe`。

## 代码

- `internal/control`：与后台交换请求，按平台选择实现。
- `internal/desktop`：单实例、托盘检测和应用菜单安装，目前只有 Linux 实现。
- `internal/lang`：界面文字。源码写中文并用 `lang.T`、`lang.F` 或 `lang.New` 取词，英文写在 `english.go`；缺少译文时测试失败。
- `internal/ui`：窗口和页面，不含连接、授权或配对规则。
