# Windows preview for Codex

Install Git, [uv](https://docs.astral.sh/uv/), Python 3.12 with Tk and a signed-in Codex CLI that supports app-server over stdio. From a checkout in PowerShell, run

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements-windows.txt
.\DeskHelm.cmd --demo --check
.\DeskHelm.cmd
```

Double-click DeskHelm.cmd to reopen the local Web client. Right-click the tray icon for Android pairing, device revocation, existing sessions, optional login startup and exit. The tray UI is in Simplified Chinese.

- **接入原会话** resumes a saved thread. Fully quit the Codex desktop app before importing the original thread. Closing a conversation window may leave the app running. While DeskHelm owns the thread, Codex reports that another app has it open and disables input for that thread. To hand it back, wait for work to finish, exit DeskHelm from the tray and reopen Codex. To keep typing in the desktop app, choose **创建分支继续** to fork the saved context. The fork has its own history but shares the project directory.
- **Android 配对与设备** issues a single-use QR code for the Android app. Use a trusted network. Paired devices can control all sessions exposed by this instance. The selected IP is remembered. The optional elevated firewall action allows the Python executable on TCP 8767 from the interface subnet on all network profiles.
- **关闭局域网连接** stops LAN access without deleting device authorizations. **登录时自动启动** toggles per-user login startup. **退出 DeskHelm** stops this instance.

The preview requests a read-only sandbox and on-request approval. Native terminal discovery, Claude, uploads, image previews, voice and public relay are outside this mode.

![Windows session picker with synthetic projects](docs/images/windows-sessions.png)

## 中文使用说明

使用 Windows 原生 Python 和 Codex app-server，不需要 WSL。

## 日常使用

双击 DeskHelm.cmd 后，蓝色图标会出现在任务栏通知区域，可能在隐藏图标里。左键打开电脑网页，右键管理手机、会话和登录自启。再次双击会打开同一实例的网页。关闭网页后，托盘服务继续运行。右键「退出 DeskHelm」会停止本实例的全部会话和监听，先等待当前任务结束。

「登录时自动启动」写入当前用户的 HKCU\Software\Microsoft\Windows\CurrentVersion\Run，值名为 DeskHelm。登录时不打开网页。启动会创建一个工作目录为本仓库的新会话，恢复上次启用的局域网监听和该地址的设备授权。历史会话需手动选取。移动仓库前先关闭自启，新目录重新配置依赖后再开启。

## Android 配对与远程操作

1. 手机和电脑连接同一个可信局域网，在手机安装[官方 Android 客户端](https://github.com/cuihuir/deskhelm/releases/latest/download/DeskHelm.apk)。
2. 右键托盘「Android 配对与设备」，选择 WLAN 的 IPv4 地址，点击「生成配对码」。不要选择 VMware 或 Hyper-V 虚拟网卡。初次启用时如有需要点击「放行防火墙」并确认 Windows 管理员授权。
3. 用 DeskHelm App 扫码。二维码包含证书指纹和一次性配对码，120 秒内有效，重新生成或关闭窗口会使旧码失效。不要分享截图。
4. 在手机选择会话，即可查看消息、发送提示和处理审批。电脑网页和手机操作同一个 DeskHelm 会话，真实消息按本机 Codex 配置计费。电脑网页仅监听回环地址，请勿将网页登录链接当作手机配对地址。

已配对设备可访问本实例全部会话，包括后续接入的历史会话。在「Android 配对与设备」选择设备 ID 后可撤销授权。右键「关闭局域网连接」立即断开所有手机并停止下次自动监听，保留设备授权。要彻底取消访问，请先撤销设备，并点击「移除规则」。

### 网络故障排查

- 监听使用选中的 IPv4 地址和 TCP 8767。Windows 规则 DeskHelm-Android-LAN-8767 限定 Python 程序、当前网卡、本机地址、同一子网和该端口，适用于包括公用网络在内的网络配置。仅在可信网络使用。无需路由器端口映射。
- WLAN 地址变化后重新选择地址、生成二维码、刷新防火墙规则并重新配对。凭据按地址隔离，保存在当前用户的 %LOCALAPPDATA%\DeskHelm\lan。原地址的授权仍然保留。
- 手机连不上时检查访客 Wi-Fi、无线设备隔离、VPN 和防火墙。电脑休眠或断网会中断连接。自启时如无线网络尚未就绪，在网络恢复后通过托盘再次启用配对。

## 延续已有 Codex 会话

右键托盘「接入已有 Codex 会话」，在最近 50 条记录中选择一个本地项目。列表和接入任务在后台运行。已接入本实例或工作目录不存在的记录会被过滤。

- **接入原会话前，请彻底退出 Codex 桌面应用。** 只关闭对话窗口可能仍会占用会话。DeskHelm 接管后，即使重新打开 Codex，该会话也会显示“被另一个应用打开”，无法在 Codex 中输入。此时可从 DeskHelm 网页或手机继续操作。
- **创建分支继续** 适合桌面端仍在使用的会话。确认后 Codex 从已保存的历史创建独立会话，手机和网页可在分支中继续。原会话和分支之后的消息互不实时同步。分支共用原项目目录，先等原窗口完成文件修改。

两种方式都会在网页和 App 显示最近 8 轮可用的用户和助手文本，不重放工具和审批。已配对设备可看到新接入的会话。要恢复 Codex 桌面端输入，请等当前任务结束，右键托盘选择「退出 DeskHelm」，再重新打开 Codex 和原会话。仅关闭网页不会释放会话。

启动和恢复均请求只读沙箱和按需审批。此版未启用文件上传、图片预览、原生终端发现、Claude、语音或外网中继。

## 命令行和测试

在本目录运行 PowerShell。指定项目的命令行模式在前台运行，按 Ctrl+C 退出。用 --codex 可指定 codex.exe。双击启动的托盘实例与前台实例独立。

```powershell
.\DeskHelm.cmd --project "C:\Projects\example"
.\DeskHelm.cmd --demo --check
.\DeskHelm.cmd --check
```

命令行恢复使用 `--resume 会话UUID --project 原项目绝对路径`，创建分支将 `--resume` 改为 `--fork`。两条检查命令分别验证模拟审批和真实 Codex 会话就绪，不发送模型消息。

如需重建依赖，使用已安装的 uv。Python 3.12 需包含 Tk。局域网测试会在所选地址使用临时端口和独立凭据。

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements-windows.txt
$env:DESKHELM_TEST_LAN_HOST = '192.168.1.25'  # 改为本机 WLAN IPv4
.venv\Scripts\python.exe -X utf8 tests\test_windows_lan.py -v
```
