"""English for each Chinese interface text (ADR 0082)."""

ENGLISH: dict[str, str] = {
    "请求使用工具 {tool}":
        "Asks to use {tool}",
    "有一条输出过大，DeskHelm 没有显示它。会话继续运行。":
        "One output was too large for DeskHelm to show. The session is still running.",
    "未能确认 Claude 权限，已暂停远程发送。请在电脑上检查该会话。":
        "Couldn't confirm Claude's access, so remote sending is paused. Check the session on the computer.",
    "Claude 拒绝了权限变更，请检查电脑端的权限策略。":
        "Claude refused the access change. Check the permission policy on the computer.",
    "Claude 在提问":
        "Claude has a question",
    "请求使用工具 {tool_name}":
        "Asks to use {tool_name}",
    "默认（推荐）":
        "Default (recommended)",
    "DeskHelm 上传的附件：{detail}":
        "Attachment uploaded with DeskHelm: {detail}",
    "请求执行命令":
        "Asks to run a command",
    "请求修改文件":
        "Asks to change files",
    "请求额外权限":
        "Asks for more permissions",
    "Codex 在提问":
        "Codex has a question",
    "计划已生成。请在电脑的 Codex 终端查看「Implement this plan?」菜单，用方向键选择后按回车。此菜单只能在终端操作。\n1. 在当前会话实施计划\n2. 新开会话实施计划，不带入当前上下文\n3. 留在 Plan 模式，继续规划":
        "The plan is ready. On the computer, find the “Implement this plan?” menu in the Codex terminal, pick with the arrow keys and press Enter. This menu works only in the terminal.\n1. Implement the plan in this session\n2. Implement the plan in a new session, without this context\n3. Stay in Plan mode and keep planning",
    "未能确认 Codex 权限。请在电脑终端核对并重新选择权限。":
        "Couldn't confirm Codex's access. Check it in the terminal on the computer and choose again.",
    "Codex 拒绝了权限变更，请检查终端设置。":
        "Codex refused the access change. Check the settings in the terminal.",
    "Codex 接入服务未能启动。":
        "The Codex link service couldn't start.",
    "请检查网关 connect 文件的所有者和权限":
        "Check the owner and permissions of the gateway's connect file",
    "公网":
        "Gateway",
    "网关 connect 文件未能运行本机的 deskhelm link":
        "The gateway's connect file doesn't run deskhelm link on this computer",
    "公网已断开，正在重连…":
        "The gateway is disconnected. Reconnecting…",
    "管理设备":
        "Manage devices",
    "公网重连后可扫码。":
        "You can scan once the gateway reconnects.",
    "公网重连后可配对。":
        "You can pair once the gateway reconnects.",
    "连接服务仍在停止，请稍后查看状态。":
        "The connection service is still stopping. Check its state again soon.",
    "选择与手机同一网络的地址。":
        "Choose the address on your phone's network.",
    "登录自启仅适用于默认 Bridge。":
        "Start at login works only with the default Bridge.",
    "这个系统上的登录自启由管理器设置。":
        "On this system, the manager sets start at login.",
    "请求无效。":
        "The request is invalid.",
    "请求过长。":
        "The request is too long.",
    "连接服务已断开。若是旧版本，请在终端运行 deskhelm，输入 q 停止后重新启动。":
        "The connection service disconnected. If it's an older version, run deskhelm in a terminal, enter q to stop it, then start it again.",
    "本机服务未能启动。":
        "Local services couldn't start.",
    "连接服务没有回应，操作结果未知，请查看最新状态。":
        "The connection service didn't answer, so the outcome is unknown. Check the current state.",
    "连接服务未运行。":
        "The connection service isn't running.",
    "配对链接":
        "Pairing link",
    "刷新二维码":
        "Refresh the QR code",
    "  q  退出":
        "  q  Quit",
    "选择与手机同一网络的地址，成功后会记住选择。":
        "Choose the address on your phone's network. DeskHelm remembers it once it works.",
    "按回车刷新":
        "press Enter to refresh",
    "{n} 秒内扫码":
        "scan within {n} seconds",
    "{network}配对  ·  {hint}":
        "{network} pairing  ·  {hint}",
    "{overlay}  请将终端放大到至少 {n} 列 × {lines} 行，再按回车。":
        "{overlay}  Enlarge the terminal to at least {n} columns × {lines} rows, then press Enter.",
    "跳过":
        "Skip",
    "已过期":
        "Expired",
    "已失效":
        "No longer valid",
    "配对码{overlay}，按回车刷新。":
        "Pairing code: {overlay}. Press Enter to refresh.",
    "已配对设备":
        "Paired devices",
    "输入要取消配对的设备编号。":
        "Enter the number of a device to unpair it.",
    "暂无已配对设备。":
        "No paired devices.",
    "请选择列表中的编号。":
        "Choose a number from the list.",
    "选择编号 > ":
        "Choose a number > ",
    "未能保存 LAN 地址，本次仍可使用。":
        "Couldn't save the LAN address. It still works this time.",
    "局域网":
        "Local network",
    "返回":
        "Back",
    "已取消配对。":
        "Device unpaired.",
    "该设备已不在列表中。":
        "That device is no longer in the list.",
    "取消设备 {selected} 的配对？":
        "Unpair device {selected}?",
    "确认取消配对":
        "Unpair",
    "二维码不可用，请选择配对链接。":
        "The QR code isn't available. Choose the pairing link.",
    "邀请无效或不完整，请重新复制整段内容。":
        "The invitation is invalid or incomplete. Copy all of it again.",
    "无法连接网关，请检查网络":
        "Can't reach the gateway. Check the network",
    "网关身份不匹配，已拒绝连接":
        "The gateway's identity doesn't match, so the connection was refused",
    "网关拒绝了这份邀请，可能已被撤销":
        "The gateway refused this invitation. It may have been revoked",
    "公网端口被占用，这份邀请可能正在另一台电脑上使用":
        "The public port is in use. Another computer may be using this invitation",
    "与网关的连接已断开":
        "Lost the connection to the gateway",
    "网关配置已移除":
        "The gateway's configuration was removed",
    "网关配置已损坏，请移除后重新粘贴邀请":
        "The gateway's configuration is damaged. Remove it and paste the invitation again",
    "网关数量已达上限，请先移除一个。":
        "You've reached the gateway limit. Remove one first.",
    "无法启动隧道程序，请重新安装 DeskHelm":
        "Couldn't start the tunnel program. Install DeskHelm again",
    "通过已信任的管理 SSH 检查并安装独立网关…":
        "Checking and installing a separate gateway over your trusted admin SSH…",
    "网关服务已启动，检查 TCP {ssh_port} 和转发授权…":
        "The gateway service is running. Checking TCP {ssh_port} and forwarding access…",
    "验证通过：临时隧道已关闭。运行 deskhelm，输入 3 启用并配对，或用 deskhelm relay{suffix} 单独连接。":
        "All checks passed and the temporary tunnel is closed. Run deskhelm and enter 3 to enable and pair it, or connect it alone with deskhelm relay{suffix}.",
    "把下面整段粘贴到 Windows 上 DeskHelm 的「连接」页。它等同于密码，只给一台电脑使用，不要公开。\n":
        "Paste all of the text below on the Connections (连接) page of DeskHelm on Windows. Treat it like a password: use it on one computer and don't share it.\n",
    "网关名须为 1–40 位字母、数字、下划线或短横线，以字母或数字开头":
        "A gateway name has 1–40 letters, digits, underscores or hyphens and starts with a letter or digit",
    "已有配置或身份不匹配，不覆盖 {name}":
        "A configuration exists or the identity doesn't match; {name} was not overwritten",
    "管理 SSH 未返回唯一的网关 Ed25519 公钥":
        "Admin SSH didn't return exactly one Ed25519 key for the gateway",
    "需要 USER@公网IPv4":
        "Needs USER@PUBLIC_IPV4",
    "管理 SSH、网关 SSH 和公网路由需要三个不同的有效端口":
        "Admin SSH, gateway SSH and the public route need three different valid ports",
    "请检查本地中继目录的权限和所有者":
        "Check the owner and permissions of the local relay directory",
    "已有本地配置，不覆盖。请用 --name 另选空目录":
        "A local configuration exists and was not overwritten. Choose another name with --name",
    "请检查专用私钥的权限和所有者":
        "Check the owner and permissions of the gateway's private key",
    "从工作站部署并验证独立 OpenSSH 网关":
        "Deploy and check a separate OpenSSH gateway from this computer",
    "管理 SSH 端口（22）":
        "admin SSH port (22)",
    "专用 SSH 端口（28767）":
        "gateway SSH port (28767)",
    "公网 HTTPS 端口（28768）":
        "public HTTPS port (28768)",
    "另存为独立网关，不改变默认连接":
        "save as a separate gateway and keep the default connection",
    "无法读取新生成的密钥":
        "Couldn't read the new key",
    "需要 USER@公网IPv4，名称须为 1–40 位字母、数字、下划线或短横线":
        "Needs USER@PUBLIC_IPV4 and a name of 1–40 letters, digits, underscores or hyphens",
    "通过已信任的管理 SSH 为这份邀请授权一个端口…":
        "Allowing one port for this invitation over your trusted admin SSH…",
    "在已有网关上为另一台电脑授权一个公网端口":
        "Allow another computer to use one public port of an existing gateway",
    "分配给这台电脑的公网 HTTPS 端口，不能与其他电脑共用":
        "public HTTPS port for this computer; not shared with any other",
    "在对方电脑上显示的名称":
        "name shown on the other computer",
    "工作站证书不匹配":
        "The computer's certificate doesn't match",
    "工作站私钥丢失，拒绝替换":
        "The computer's private key is missing; it won't be replaced",
    "部署失败，请检查上方提示、管理 SSH 主机信任和 sudo 权限。":
        "Deployment failed. Check the messages above, the admin SSH host trust and sudo access.",
    "部署检查失败：{error}":
        "The deployment check failed: {error}",
    "公网不通时请检查安全组和防火墙 TCP {ssh_port}/{port}，修复后重跑。":
        "If the public address can't be reached, check the security group and firewall for TCP {ssh_port}/{port}, then run this again.",
    "未能授权，请检查上方提示、管理 SSH 主机信任和 sudo 权限。":
        "Couldn't allow the port. Check the messages above, the admin SSH host trust and sudo access.",
    "未能生成邀请：{error}":
        "Couldn't create the invitation: {error}",
    "未认证请求没有返回 401":
        "An unauthenticated request didn't return 401",
    "转发已确认，检查公网 TCP {port}、TLS 1.3、证书和认证…":
        "Forwarding works. Checking public TCP {port}, TLS 1.3, the certificate and sign-in…",
    "授权已添加，但公网检查未通过：{error}\n请放行 TCP {ssh_port} 和 {port}，邀请仍然有效。":
        "The port was allowed, but the public check failed: {error}\nOpen TCP {ssh_port} and {port}. The invitation still works.",
    "专用 SSH 或转发未获确认：检查 TCP {ssh_port}、公钥和 TCP {port} 占用":
        "Gateway SSH or forwarding couldn't be confirmed: check TCP {ssh_port}, the key and whether TCP {port} is in use",
    "端口已占用，请退出原服务后再启动":
        "The port is in use. Quit the other service, then start again",
    "Web 总览":
        "Web overview",
    "局域网配对":
        "Pair on the local network",
    "公网网关":
        "Gateways",
    "未启动":
        "Not started",
    "已跳过":
        "Skipped",
    "已暂停":
        "Paused",
    "远程访问已暂停，但未能保存。重新启动连接服务后会恢复。":
        "Remote access is paused, but this couldn't be saved. It resumes when the connection service restarts.",
    "  1  Web 总览":
        "  1  Web overview",
    "  2  局域网配对（{lan}）":
        "  2  Pair on the local network ({lan})",
    "  3  公网网关（{state}）":
        "  3  Gateways ({state})",
    "     已认证用户可将支持切换的 Codex 或受管 Claude 会话设为完全访问，不受工作目录授权限制。":
        "     Signed-in users can give supported Codex and managed Claude sessions full access, whatever directories you allow.",
    "  0  收起菜单，保持服务运行":
        "  0  Hide the menu and keep services running",
    "  q  退出并停止连接服务":
        "  q  Quit and stop the connection service",
    "\n输入编号后按回车。随时运行 deskhelm 回到这里。":
        "\nEnter a number. Run deskhelm any time to come back here.",
    "DeskHelm  ·  连接管理\n":
        "DeskHelm  ·  Connections\n",
    "运行中":
        "Running",
    "未响应，重新运行 deskhelm 可恢复":
        "Not responding. Run deskhelm again to restore it",
    "本机会话发现  {status}\n":
        "Session discovery  {status}\n",
    "Web 登录链接":
        "Web sign-in link",
    "Web 状态":
        "Web status",
    "  7  工作目录（已授权 {n} 个）":
        "  7  Working directories ({n} allowed)",
    "  7  工作目录（未授权，选择后可新建会话）":
        "  7  Working directories (none allowed; choose one to start sessions remotely)",
    "     已认证用户可新建完全访问的 Codex 或受管 Claude，操作范围不限于授权目录。":
        "     Signed-in users can start Codex or managed Claude with full access, which reaches beyond these directories.",
    "  8  恢复远程访问（已暂停，手机无法连接）":
        "  8  Resume remote access (paused, phones can't connect)",
    "  8  暂停远程访问，断开所有手机":
        "  8  Pause remote access and disconnect every phone",
    "旧版或单独运行的入口请先在原终端退出，再用 q 停止本次服务并重新启动。":
        "Quit an older or separate service in its own terminal first, then stop this one with q and start again.",
    "请输入菜单中的编号。":
        "Enter a number from the menu.",
    "已停止连接服务。Agent 会话保持运行。":
        "The connection service has stopped. Agent sessions keep running.",
    "连接管理服务属于其他用户。":
        "The connection service belongs to another user.",
    "未找到局域网地址，启动时用 --host 指定电脑的 Wi-Fi 或以太网 IPv4":
        "No local network address found. Start with --host and the computer's Wi-Fi or Ethernet IPv4",
    "连接服务启动超时。请重新运行 deskhelm。":
        "The connection service took too long to start. Run deskhelm again.",
    "服务仍在运行。输入 deskhelm 返回连接管理。":
        "Services are still running. Run deskhelm to come back.",
    "\n如果旧版或独立入口仍在运行，请先在原终端退出，再运行 deskhelm。":
        "\nIf an older or separate service is still running, quit it in its own terminal, then run deskhelm.",
    "连接服务正在启动或没有回应。":
        "The connection service is starting or not responding.",
    "无法读取网络配置":
        "Couldn't read the network configuration",
    "连接服务未能启动。":
        "The connection service couldn't start.",
    "连接管理已断开。请重新运行 deskhelm。":
        "The connection menu disconnected. Run deskhelm again.",
    "服务已在运行，未改动配置。输入 deskhelm 打开管理页。如需换参数，先在管理页输入 q 停止服务。":
        "Services are already running and keep their settings. Run deskhelm to open the menu. To change options, enter q there first.",
    "已在另一个终端打开连接管理。":
        "The connection menu opened in another terminal.",
    "连接服务不支持这个操作，请重新启动连接服务。":
        "The connection service doesn't support this. Restart it.",
    "这个系统上的 DeskHelm 暂不支持这个操作。":
        "DeskHelm doesn't support this on this system yet.",
    "没有可用的入口，无法读取会话。":
        "Sessions can't be read because nothing is listening.",
    "本机 Web 未运行。":
        "The local Web page isn't running.",
    "局域网入口未运行。":
        "The local network listener isn't running.",
    "网关未连接，连接后可配对。":
        "The gateway isn't connected. Pair once it is.",
    "目录列表已变更，请重新选择。":
        "The directory list changed. Choose again.",
    "返回内容过长。":
        "The reply is too long.",
    "监听已停止":
        "Stopped listening",
    "已打开过多管理窗口，请先关闭一个。":
        "Too many manager windows are open. Close one first.",
    "正在连接":
        "Connecting",
    "{reason}，{delay} 秒后重试":
        "{reason}, retrying in {delay} s",
    "正在重连":
        "Reconnecting",
    "已停用":
        "Off",
    "本次已跳过":
        "Skipped this time",
    "未连接":
        "Not connected",
    "尚未配置":
        "Not set up",
    "{n} 个，均已停用":
        "{n} saved, all off",
    "  0  返回\n  q  停止服务":
        "  0  Back\n  q  Stop services",
    "无法安全读取网关选择，本次未自动连接公网。":
        "Couldn't read the saved gateway choices safely, so none connected.",
    "找不到这个网关，请刷新列表。":
        "That gateway wasn't found. Refresh the list.",
    "远程访问已暂停，恢复后才能连接网关。":
        "Remote access is paused. Resume it to connect a gateway.",
    "已连接":
        "Connected",
    "默认网关":
        "Default gateway",
    "DeskHelm  ·  公网网关\n":
        "DeskHelm  ·  Gateways\n",
    "  2  停用，断开经此网关连接的手机":
        "  2  Turn off and disconnect phones using this gateway",
    "输入编号，启用、停用或配对。已配对的手机无需重新扫码。\n":
        "Enter a number to turn on, turn off or pair. Paired phones don't need to scan again.\n",
    "尚未配置网关。用 deskhelm relay setup USER@公网IPv4 部署。":
        "No gateway yet. Deploy one with deskhelm relay setup USER@PUBLIC_IPV4.",
    "  1  配对二维码":
        "  1  Pairing QR code",
    "  远程访问已暂停，返回后选 8 恢复。":
        "  Remote access is paused. Go back and enter 8 to resume it.",
    "  2  停用":
        "  2  Turn off",
    "  1  启用，以后运行 deskhelm 时自动连接":
        "  1  Turn on and connect whenever deskhelm runs",
    "默认":
        "Default",
    "  1  重试连接":
        "  1  Try again",
    "  1  连接":
        "  1  Connect",
    "请选择真实目录，不能使用符号链接。":
        "Choose a real directory, not a symbolic link.",
    "目录已变更，请重新选择。":
        "The directory changed. Choose again.",
    "已跳过变更或失效的工作目录，请重新授权。":
        "Skipped working directories that changed or no longer exist. Allow them again.",
    "无法安全读取已保存的工作目录，未开放目录。":
        "Couldn't read the saved working directories safely, so none are allowed.",
    "DeskHelm  ·  新建会话的工作目录\n":
        "DeskHelm  ·  Working directories for new sessions\n",
    "工作目录由启动参数指定，本次不能修改。":
        "Working directories were set by startup options and can't be changed this time.",
    "该目录已授权。":
        "That directory is already allowed.",
    "最多保存 32 个工作目录。":
        "You can save up to 32 working directories.",
    "工作目录配置过长。":
        "The working directory settings are too long.",
    "  1  确认移除授权，已启动的 Agent 继续运行":
        "  1  Remove access; agents already started keep running",
    "保存后，本次及以后启用的 Web、局域网和公网中继的已认证用户":
        "Once saved, signed-in users of Web, the local network and gateways, now and later,",
    "都可浏览此目录及其子目录，并在其中启动 Agent。":
        "can browse this directory and everything in it, and start agents there.",
    "完全访问的 Codex 或受管 Claude 可免审批执行命令、修改目录外的文件。\n":
        "Codex or managed Claude with full access can run commands and change files elsewhere without approval.\n",
    "  1  确认授权并保存":
        "  1  Allow and save",
    "  1  选择当前目录及其子目录":
        "  1  Choose this directory and everything in it",
    "目录条目过多，请使用 --launch-root 指定目录。":
        "The directory has too many entries. Use --launch-root to name one.",
    "  2  上一级":
        "  2  Up",
    "  3  上一页":
        "  3  Previous page",
    "  4  下一页":
        "  4  Next page",
    "本次由启动参数指定。输入 q 停止后，可用 deskhelm 管理常用目录。":
        "Set by startup options this time. Stop with q, then use deskhelm to manage your usual directories.",
    "  2  浏览电脑，选择其他目录":
        "  2  Browse this computer for another directory",
    "  1  添加 ~/project":
        "  1  Add ~/project",
    "\n已授权，输入编号可移除":
        "\nAllowed. Enter a number to remove one",
    "\n尚未授权目录。":
        "\nNo directories allowed yet.",
    "DeskHelm 设置":
        "DeskHelm settings",
    "下次对这个 Bridge 运行 deskhelm web 时使用已保存的端口。--port 可覆盖。":
        "The next deskhelm web for this Bridge uses the saved port. --port overrides it.",
    "已放弃未保存的修改。":
        "Unsaved changes discarded.",
    "已保存 {saved}　待保存 {draft}":
        "saved {saved}, unsaved {draft}",
    "\n网页端口　{port_status}":
        "\nWeb port  {port_status}",
    "已保存。":
        "Saved.",
    "请输入 e、s 或 q。":
        "Enter e, s or q.",
    "网页端口（1–65535，0 自动分配，回车返回）> ":
        "Web port (1–65535, 0 for automatic, Enter to go back) > ",
    "请输入 0 到 65535 的整数。":
        "Enter a whole number from 0 to 65535.",
    "没有待保存的修改。":
        "Nothing to save.",
    "e 修改 · s 保存 · q 退出 > ":
        "e edit · s save · q quit > ",
    "保存失败：{error}":
        "Couldn't save: {error}",
    "已启用登录自启，本机 Bridge 和会话发现服务已启动。":
        "Start at login is on. The local Bridge and session discovery are running.",
    "{path} 已有其他配置，未改动。":
        "{path} has other content and was not changed.",
    "systemd 已从其他位置加载 {unit}，未改动。":
        "systemd loaded {unit} from another place; nothing was changed.",
    "已关闭登录自启，当前服务和 Agent 会话继续运行。":
        "Start at login is off. Current services and agent sessions keep running.",
    "请先安装 DeskHelm 到 ~/.local/bin，再运行 deskhelm init。":
        "Install DeskHelm to ~/.local/bin first, then run deskhelm init.",
    "已启用登录自启，但本机服务未就绪。":
        "Start at login is on, but local services aren't ready.",
    "DeskHelm 本机服务 · Bridge 和会话发现":
        "DeskHelm local services · Bridge and session discovery",
    "登录自启不会开放 Web、局域网或公网中继。":
        "Start at login never opens Web, the local network or a gateway.",
    "  1  启用登录自启并立即启动":
        "  1  Turn on start at login and start now",
    "  2  关闭登录自启，保留当前服务":
        "  2  Turn off start at login, keep current services",
    "  0  保持现状（默认）":
        "  0  Leave as is (default)",
    "无法管理 systemd 用户服务。":
        "Couldn't manage systemd user services.",
    "未更改登录自启。可运行 deskhelm init --autostart 启用。":
        "Start at login is unchanged. Turn it on with deskhelm init --autostart.",
    "请输入 1、2 或 0。":
        "Enter 1, 2 or 0.",
    "deskhelm: 登录自启设置失败：{error}\n可运行 deskhelm 手动启动。":
        "deskhelm: couldn't set start at login: {error}\nRun deskhelm to start by hand.",
    "未创建 DeskHelm 登录自启服务。":
        "DeskHelm has no start-at-login service here.",
    "没有会话":
        "No sessions",
    "已聚焦这个会话":
        "Session focused",
    "已交给 Agent":
        "Sent to the agent",
    "这个操作已过期":
        "This action expired",
    "操作来源不匹配":
        "The action came from somewhere else",
    "这个操作无法发送":
        "This action can't be sent",
    "重复的操作冲突":
        "This conflicts with an earlier action",
    "操作记录已满，请稍后再试":
        "Too many recent actions. Try again soon",
    "找不到这个会话":
        "Session not found",
    "这个会话不在活动状态":
        "This session isn't active",
    "这里不能发出这个操作":
        "This action isn't allowed here",
    "这个 Agent 不支持这个操作":
        "This agent doesn't support this action",
    "找不到这条批准请求":
        "Approval request not found",
    "这条批准已经处理过":
        "This approval was already handled",
    "Agent 当前无法接收这个操作":
        "The agent can't take this action right now",
    "操作可能没有完成，请查看 Agent":
        "The action may not have finished. Check the agent",
    "已排队，这一轮结束后发送":
        "Queued. Sends when this turn ends",
    "已撤回":
        "Withdrawn",
    "已手动处理，未发送回答":
        "Handled by hand, no answer sent",
    "排队的消息已满，请等这一轮结束":
        "The queue is full. Wait for this turn to end",
    "这条消息已经发出，或不在队列里":
        "This message was already sent or isn't in the queue",
    "Bridge 暂时不可用":
        "The Bridge isn't available right now",
    "与 Bridge 的连接中断，结果未知":
        "Lost the connection to the Bridge. The outcome is unknown",
    "Bridge 没有及时回应，结果未知":
        "The Bridge didn't answer in time. The outcome is unknown",
    "操作太多，请稍后再试":
        "Too many actions. Try again soon",
    "附件或文件名无效，请重新选择":
        "The attachment or its name isn't valid. Choose again",
    "附件超过 8 MiB，请选择较小的文件":
        "The attachment is over 8 MiB. Choose a smaller file",
    "电脑上的附件暂存空间已满":
        "The computer's attachment space is full",
    "电脑无法暂存这个附件":
        "The computer can't store this attachment",
    "电脑正在接收其他附件，请稍后再试":
        "The computer is receiving other attachments. Try again soon",
    "附件上传超时，请检查连接":
        "The upload timed out. Check the connection",
    "排队中 · 这一轮结束后发送":
        "Queued · sends when this turn ends",
    "没有发出：Agent 一直无法接收":
        "Not sent: the agent couldn't take it",
    "没有发出：Agent 不支持":
        "Not sent: the agent doesn't support it",
    "发送结果未知，请查看 Agent":
        "Outcome unknown. Check the agent",
    "启动中":
        "Starting",
    "空闲":
        "Idle",
    "工作中":
        "Working",
    "等待批准":
        "Waiting for approval",
    "等待输入":
        "Waiting for input",
    "仅发现":
        "Discovered only",
    "这一轮已完成":
        "Turn finished",
    "这一轮已中断":
        "Turn interrupted",
    "这一轮失败":
        "Turn failed",
    "Agent 报告了错误":
        "The agent reported an error",
    "用量已到上限":
        "Usage limit reached",
    "需要重新登录":
        "Sign-in needed",
    "Agent 的回应无法识别":
        "The agent's reply wasn't recognized",
    "与 Agent 的连接中断":
        "Lost the connection to the agent",
    "Agent 进程已退出":
        "The agent process ended",
    "Agent 没有及时回应":
        "The agent didn't answer in time",
    "已批准":
        "Approved",
    "已拒绝":
        "Rejected",
    "已回答":
        "Answered",
    "已手动处理":
        "Handled by hand",
    "已在 Agent 里回答":
        "Answered in the agent",
    "已在 Agent 里处理":
        "Handled in the agent",
    "已取消":
        "Cancelled",
    "结果未知":
        "Outcome unknown",
    "命令":
        "Command",
    "修改文件":
        "File change",
    "搜索":
        "Search",
    "工具":
        "Tool",
    "完成":
        "Done",
    "失败":
        "Failed",
    "退出码 {code}":
        "Exit code {code}",
    "已停止":
        "Stopped",
    "{text}：{reason}":
        "{text}: {reason}",
    "{text}，{reason}":
        "{text}, {reason}",
    "j/k 移动 · f 聚焦 · i 中断 · a 批准 · r 拒绝 · q 退出":
        "j/k move · f focus · i interrupt · a approve · r reject · q quit",
    "j/k 移动 · q 退出":
        "j/k move · q quit",
    "请在原生终端查看对话或继续操作。":
        "See the conversation or continue in its own terminal.",
    "你：{said} · {state}":
        "You: {said} · {state}",
    "批准请求：{summary}":
        "Approval request: {summary}",
    "提问：{prompt}":
        "Question: {prompt}",
    "Bridge 已重启，更早的活动不会补上":
        "The Bridge restarted. Earlier activity won't come back",
    "这个会话没有等待批准的请求":
        "This session has nothing to approve",
    "这个会话有 {n} 条请求，先处理第一条":
        "This session has {n} requests. Handling the first",
    "会话":
        "Sessions",
    "  （没有会话）":
        "  (no sessions)",
    "  待批准 {pending}":
        "  {pending} to approve",
    "选中":
        "Selected",
    "  无":
        "  None",
    "你":
        "You",
    "系统":
        "System",
    "：{detail}":
        ": {detail}",
    "（未连上 Bridge）":
        " (not connected to the Bridge)",
    "  最近活动：":
        "  Recent activity:",
    "提示：{notice}":
        "Notice: {notice}",
    "  上一轮：{outcome}":
        "  Last turn: {outcome}",
    "可在这里处理":
        "Handle it here",
    "请在 Agent 里处理":
        "handle it in the agent",
    "  {kind}（{remaining} 秒，{how}）：{summary}":
        "  {kind} ({remaining} s, {how}): {summary}",
    "（打开后还没有活动）":
        "(no activity since this opened)",
    "请求使用工具 command":
        "Asks to use command",
    "这一步被拒绝了，没有执行。":
        "That step was rejected and didn't run.",
    "这是模拟会话的回复。你说：{said}":
        "This is a reply from the simulated session. You said: {said}",
    "后台":
        "background",
    "前台":
        "foreground",
    "先复制命令。等任务结束后退出 Claude Code，在原项目目录运行该命令。":
        "Copy the command first. When the task ends, quit Claude Code and run the command in the original project directory.",
    "已在 {path} 启用 Codex 和 Claude 接入。请打开新终端，或在当前终端运行：\n  exec {shell}":
        "Codex and Claude integration is on in {path}. Open a new terminal, or run this here:\n  exec {shell}",
    "deskhelm: 这次启动无法接入，Codex 照常运行，手机和 Web 上显示为“仅发现”。":
        "deskhelm: this launch can't be joined. Codex runs as usual and shows as “Discovered only” on the phone and Web.",
}
