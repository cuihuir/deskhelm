"""Windows tray, Android pairing and local session selection."""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
import socket
import subprocess
import time
import tkinter as tk
from tkinter import messagebox, ttk
import webbrowser
import winreg

from PIL import Image, ImageDraw
import pystray
from pystray import Menu, MenuItem as Item
import segno
import win32api
import win32event
import win32process
from win32com.shell import shell, shellcon

from deskhelm_web.lan import LanSurface, PAIR_CODE_LIFETIME_SECONDS
from windows_sessions import list_sessions

ROOT = Path(__file__).resolve().parent
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
SETTINGS = r"Software\DeskHelm"
START = subprocess.list2cmdline([str(ROOT / ".venv/Scripts/pythonw.exe"), "-X", "utf8",
                                str(ROOT / "windows.py"), "--tray", "--silent"])


def setting(path, name):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            return winreg.QueryValueEx(key, name)[0]
    except FileNotFoundError:
        return ""


def save(path, name, value):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as key:
        if value:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        elif setting(path, name):
            winreg.DeleteValue(key, name)


class Tray:
    def __init__(self, endpoint, exe, login, activation, attach, hosts):
        self.endpoint, self.exe, self.login = endpoint, exe, login
        self.activation, self.attach, self.hosts = activation, attach, hosts
        self.lan = None
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.report_callback_exception = lambda kind, error, trace: messagebox.showerror("DeskHelm", str(error))
        self.panel = None
        self.worker = ThreadPoolExecutor(max_workers=1)
        image = Image.new("RGBA", (64, 64))
        drawing = ImageDraw.Draw(image)
        drawing.rounded_rectangle((0, 0, 63, 63), radius=15, fill="#4d7cff")
        drawing.line([(13, 39), (32, 15), (51, 39)], fill="white", width=5)
        drawing.arc((11, 24, 53, 52), 0, 180, fill="white", width=5)
        drawing.arc((22, 32, 42, 43), 10, 170, fill="white", width=4)
        self.icon = pystray.Icon("DeskHelm", image, "DeskHelm · 右键管理", Menu(
            Item("打开网页", lambda: self.root.after(0, self.open_web), default=True),
            Item("Android 配对与设备", lambda: self.root.after(0, self.pair)),
            Item("接入已有 Codex 会话", lambda: self.root.after(0, self.sessions), enabled=bool(exe)),
            Item("关闭局域网连接", lambda: self.root.after(0, self.disable_lan), enabled=lambda _: bool(self.lan)),
            Menu.SEPARATOR,
            Item("登录时自动启动", self.autostart, checked=lambda _: setting(RUN, "DeskHelm") == START),
            Item("退出 DeskHelm", lambda: self.root.after(0, self.root.quit)),
        ))

    def autostart(self):
        save(RUN, "DeskHelm", "" if setting(RUN, "DeskHelm") == START else START)

    def open_web(self):
        webbrowser.open(self.login)

    def activate(self):
        if win32event.WaitForSingleObject(self.activation, 0) == 0:
            self.open_web()
        self.root.after(350, self.activate)

    def run(self, silent, pair=False):
        self.icon.run_detached()
        try:
            address = setting(SETTINGS, "LanAddress")
            if address:
                try:
                    self.enable_lan(address)
                except (OSError, RuntimeError, ValueError) as error:
                    self.icon.notify(f"上次的局域网地址不可用，请重新配对。\n{error}", "DeskHelm")
            if not silent:
                self.open_web()
            if pair:
                self.root.after(250, lambda: self.pair(generate=True))
            self.activate()
            self.root.mainloop()
        finally:
            self.icon.stop()
            self.worker.shutdown(cancel_futures=True)
            if self.lan:
                self.lan.close()
            self.root.destroy()

    def enable_lan(self, address):
        if self.lan and self.lan.host == address:
            return
        lan = LanSurface(self.endpoint, host=address, port=8767)
        lan.start()
        if self.lan:
            self.lan.close()
        self.lan = lan
        self.icon.update_menu()

    def disable_lan(self):
        self.close_panel()
        if self.lan:
            self.lan.close()
            self.lan = None
        save(SETTINGS, "LanAddress", "")
        self.icon.update_menu()

    def close_panel(self):
        if self.lan:
            self.lan.clear_pairing()
        if self.panel:
            self.panel.destroy()
            self.panel = None

    def window(self, title):
        self.close_panel()
        self.panel = tk.Toplevel(self.root)
        self.panel.protocol("WM_DELETE_WINDOW", self.close_panel)
        self.panel.title("DeskHelm  ·  " + title)
        self.panel.resizable(False, False)
        self.panel.attributes("-topmost", True)
        self.panel.after(350, lambda: self.panel.attributes("-topmost", False))
        frame = ttk.Frame(self.panel, padding=20)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=title, font=("Microsoft YaHei UI", 15, "bold")).pack(anchor="w")
        return frame

    def sessions(self):
        frame = self.window("接入已有 Codex 会话")
        notice = (
            "接入原会话前，请彻底退出 Codex 桌面应用。只关闭对话窗口可能仍会占用会话。\n"
            "接管期间，Codex 会提示“被另一个应用打开”，无法在该会话中输入。"
        )
        ttk.Label(frame, text=notice, foreground="#854400", justify="left").pack(anchor="w", pady=(10, 0))
        info = ttk.Label(frame, text="正在读取本机最近的会话…")
        info.pack(anchor="w", pady=10)
        listing = ttk.Treeview(frame, columns=("title", "cwd"), show="headings", height=14, selectmode="browse")
        listing.heading("title", text="会话")
        listing.heading("cwd", text="项目目录")
        listing.column("title", width=410)
        listing.column("cwd", width=310)
        listing.pack()
        rows = {}
        actions = ttk.Frame(frame)
        actions.pack(fill="x", pady=(12, 0))

        def run(task, done):
            for button in actions.winfo_children():
                button.config(state="disabled")
            future = self.worker.submit(task)

            def poll():
                if not future.done():
                    frame.after(80, poll)
                    return
                for button in actions.winfo_children():
                    button.config(state="normal")
                error = future.exception()
                if error:
                    info.config(text=str(error), foreground="#ae321f", wraplength=700)
                else:
                    done(future.result())

            poll()

        def loaded(sessions):
            for identity, title, cwd in sessions:
                if identity not in self.hosts:
                    rows[identity] = title, cwd
                    listing.insert("", "end", iid=identity, values=(title, str(cwd)))
            info.config(text=f"可选 {len(rows)} 个会话。如需保留 Codex 桌面端的输入功能，请选「创建分支继续」。")

        def opened(key):
            self.close_panel()
            self.open_web()

        def resume(fork=False):
            if not listing.selection() or original.instate(["disabled"]):
                return
            identity = listing.selection()[0]
            title, cwd = rows[identity]
            detail = ("从已保存的上下文创建新会话，后续消息与原会话独立。" if fork else
                      notice + "\n要回到 Codex 输入，请先从托盘退出 DeskHelm，再重新打开 Codex。")
            if not messagebox.askokcancel("接入 Codex", f"{title}\n{cwd}\n\n{detail}\n已配对手机也将能查看并操作该会话。", parent=self.panel):
                return
            info.config(text="正在创建分支…" if fork else "正在接入原会话…", foreground="#2457ab")
            run(lambda: self.attach(cwd, identity, fork), opened)

        original = ttk.Button(actions, text="接入原会话", command=resume)
        original.pack(side="right")
        ttk.Button(actions, text="创建分支继续", command=lambda: resume(True)).pack(side="right", padx=8)
        listing.bind("<Double-1>", lambda event: resume())
        run(lambda: list_sessions(self.exe), loaded)

    def pair(self, generate=False):
        frame = self.window("连接 Android 手机")
        ttk.Label(frame, text="电脑和手机连接同一个局域网，用 DeskHelm App 扫码。").pack(anchor="w", pady=(5, 12))
        addresses = socket.gethostbyname_ex(socket.gethostname())[2]
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
            route.connect(("192.0.2.1", 9))
            preferred = route.getsockname()[0]
        choices = list(dict.fromkeys([preferred, *addresses]))
        row = ttk.Frame(frame)
        row.pack(fill="x")
        address = ttk.Combobox(row, values=choices, state="readonly", width=20)
        address.set(self.lan.host if self.lan else preferred)
        address.pack(side="left")
        qr = ttk.Label(frame, anchor="center", text="点击「生成配对码」启用局域网连接", padding=8)
        qr.pack(pady=8)
        status = ttk.Label(frame, foreground="#2457ab")
        status.pack()
        devices = ttk.Combobox(frame, state="readonly", width=32)
        devices.pack(pady=8)
        buttons = ttk.Frame(frame)
        buttons.pack(fill="x")
        timer = None

        def refresh():
            ids = self.lan.list_devices() if self.lan else []
            devices["values"] = ids
            devices.set(ids[0] if ids else "暂无已配对设备")

        def revoke():
            if self.lan and devices.get() in self.lan.list_devices():
                self.lan.revoke(devices.get())
                refresh()
                status.config(text="已撤销该设备的访问权限")

        def issue():
            nonlocal timer
            self.enable_lan(address.get())
            save(SETTINGS, "LanAddress", self.lan.host)
            output = BytesIO()
            segno.make(self.lan.issue_pairing(), error="m").save(output, kind="png", scale=5)
            qr.image = tk.PhotoImage(data=output.getvalue())
            qr.configure(image=qr.image, text="")
            expires = time.monotonic() + PAIR_CODE_LIFETIME_SECONDS
            refresh()

            def tick():
                nonlocal timer
                state = self.lan.pairing_status()
                if state == "pending":
                    status.config(text=f"{self.lan.host}:8767   ·   {max(0, int(expires - time.monotonic()))} 秒后失效")
                    timer = frame.after(500, tick)
                else:
                    timer = None
                    qr.configure(image="", text="配对成功" if state == "inactive" else "二维码已过期")
                    status.config(text="请在手机上选择会话" if state == "inactive" else "请重新生成配对码")
                    refresh()

            if timer:
                frame.after_cancel(timer)
            tick()

        def firewall(remove=False):
            if not self.lan and not remove:
                raise ValueError("请先生成配对码。")
            args = ["-NoProfile", "-ExecutionPolicy", "RemoteSigned", "-File", str(ROOT / "windows_firewall.ps1"),
                    "-Address", self.lan.host if self.lan else address.get(), "-Program", win32api.GetModuleFileName(0)]
            if remove:
                args.append("-Remove")
            result = shell.ShellExecuteEx(fMask=shellcon.SEE_MASK_NOCLOSEPROCESS, lpVerb="runas",
                                         lpFile="powershell.exe", lpParameters=subprocess.list2cmdline(args), nShow=0)
            handle = result["hProcess"]
            win32event.WaitForSingleObject(handle, win32event.INFINITE)
            if win32process.GetExitCodeProcess(handle):
                raise RuntimeError("防火墙操作失败，请检查管理员权限和网络配置。")
            messagebox.showinfo("DeskHelm", "已移除规则。" if remove else "已允许当前网卡同一子网访问 TCP 8767。", parent=self.panel)

        ttk.Button(row, text="生成配对码", command=issue).pack(side="right")
        ttk.Button(buttons, text="撤销选中设备", command=revoke).pack(side="left")
        ttk.Button(buttons, text="放行防火墙", command=firewall).pack(side="left", padx=6)
        ttk.Button(buttons, text="移除规则", command=lambda: firewall(True)).pack(side="left")
        ttk.Label(frame, text="请仅在可信网络启用。关闭窗口会使未使用的二维码失效。\n已配对手机可访问本实例的全部会话。", foreground="#505866").pack(anchor="w", pady=(12, 0))
        refresh()
        if generate:
            issue()
