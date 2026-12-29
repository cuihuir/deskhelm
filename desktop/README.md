# DeskHelm 桌面管理器

不用终端管理 DeskHelm 的连接服务：启动和停止、配对和撤销手机、开关公网网关、授权工作目录、查看会话列表。
它不是聊天界面。关闭窗口后手机仍可连接。设计见 [ADR 0077](../docs/decisions/0077-desktop-manager.md)。

| 平台 | 状态 |
| --- | --- |
| Linux | 可用，需要已安装同版本的 DeskHelm |
| Windows | 可编译和打开，后台尚未支持，不能管理任何内容 |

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

中文使用系统字体。Linux 若显示方块，请安装中文字体，例如 `google-noto-sans-cjk-vf-fonts`。

## 运行

```bash
build/deskhelm-desktop
```

程序先找 `~/.local/bin/deskhelm`，再找 `PATH`。`--deskhelm` 指定其他命令，`--socket` 指定其他 Bridge 的
绝对路径。若提示连接服务是旧版本，在终端运行 `deskhelm`，输入 `q` 停止后重新启动。

## 测试

```bash
go vet ./...
go test ./...
cd .. && uv run --locked python -m unittest tests.test_serve_manage tests.test_serve tests.test_serve_reopen
```

界面测试使用 Fyne 的测试驱动，不打开窗口。检查真实窗口时使用 Xvfb，并把 `HOME`、`XDG_CONFIG_HOME`、
`XDG_STATE_HOME` 和 `XDG_RUNTIME_DIR` 指向临时目录，避免接触正在使用的 DeskHelm。

## 代码

- `internal/control`：与后台交换请求，按平台选择实现。
- `internal/ui`：窗口和页面，不含连接、授权或配对规则。
