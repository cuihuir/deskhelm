"""Drive the installed app on an emulator against a private Bridge and scripted sessions."""

import argparse
import importlib.util
import os
import re
import subprocess
import sys
import tempfile
import time
import uuid
import xml.etree.ElementTree as ET
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SHOTS = None
ADB = []
DUMP = f"/data/local/tmp/deskhelm-{uuid.uuid4().hex}.xml"
spec = importlib.util.spec_from_file_location("webcheck", ROOT / "tools/check-web-page.py")
W = importlib.util.module_from_spec(spec)
spec.loader.exec_module(W)
# 真实宿主始终会提供默认推理强度，即使是空值。
for model in W.CATALOG["models"]:
    model.setdefault("default_effort", "")
from deskhelm_protocol import EffectKind as E, FactKind as F, InputSupport
from deskhelm_host import SessionState
from deskhelm_host.images import store_image


def adb(*args, check=True):
    return subprocess.run([*ADB, *args], check=check, capture_output=True, timeout=60).stdout


def shell(cmd):
    return adb("shell", cmd).decode(errors="replace")


def nodes():
    for _ in range(12):
        shell(f"rm -f {DUMP}; uiautomator dump {DUMP}")
        raw = adb("exec-out", "cat", DUMP, check=False)
        if raw.startswith(b"<?xml"):
            return [n.attrib for n in ET.fromstring(raw).iter("node") if n.get("package") == "io.deskhelm.android"]
        time.sleep(0.4)
    raise AssertionError("no UI dump")


def matches(n, want):
    """A tuple names one element in each language."""
    return any(one in (n["text"], n["content-desc"]) for one in (want if isinstance(want, tuple) else (want,)))


def find(want, timeout=10, part=False, last=False):
    end = time.monotonic() + timeout
    while True:
        seen = nodes()
        found = [n for n in seen if (want in n["text"] or want in n["content-desc"] if part else matches(n, want))]
        if found:
            return found[-1 if last else 0]
        if time.monotonic() > end:
            raise AssertionError(f"未找到界面元素：{want}")

def tap(n):
    if isinstance(n, (str, tuple)):
        n = find(n)
    a, b, c, d = map(int, re.findall(r"\d+", n["bounds"]))
    shell(f"input tap {(a + c) // 2} {(b + d) // 2}")


def shown(want):
    return any(matches(n, want) for n in nodes())


def gone(want, timeout=8):
    end = time.monotonic() + timeout
    while shown(want):
        if time.monotonic() > end:
            return False
    return True


def shot(name):
    if SHOTS:
        (SHOTS / f"{name}.png").write_bytes(adb("exec-out", "screencap", "-p"))


def prompt():
    return find(("指令", "Prompt"))


MENU, CLOSE_MENU = ("打开会话菜单", "Open session menu"), ("关闭会话菜单", "Close session menu")
SETTINGS = ("设置", "Settings")
# Path and Accept-Language of every request the app made.
ASKED = []


def open_settings():
    tap(MENU)
    find(CLOSE_MENU)
    time.sleep(0.5)
    shot("menu")
    tap(SETTINGS)
    find(("语言", "Language"))
    time.sleep(0.5)


def leave_settings():
    shell("input keyevent BACK")
    time.sleep(1)
    if shown(CLOSE_MENU):
        shell("input keyevent BACK")
        gone(CLOSE_MENU)
    prompt()


def switch_language(name, title):
    """Chooses a language on the settings page, which stays open."""
    tap(("语言", "Language"))
    tap(find(name, last=True))
    find(title)
    time.sleep(1)


def asked(since, language, timeout=10):
    """The event stream opened again, and every request since then names the language."""
    end = time.monotonic() + timeout
    while not any(path.startswith("/api/events") for path, _ in ASKED[since:]):
        if time.monotonic() > end:
            return False
        time.sleep(0.2)
    return all(value == language for _, value in ASKED[since:])


def hint(want, timeout=8):
    end = time.monotonic() + timeout
    while True:
        value = prompt()["text"]
        if value == want or time.monotonic() > end:
            if value != want:
                print("   hint was:", value)
            return value == want


def typed(text):
    tap(prompt())
    shell("input text " + text.replace(" ", "%s"))
    end = time.monotonic() + 8
    while prompt()["text"] != text:
        assert time.monotonic() < end, prompt()["text"]


check = W.Check()
IDLE, BUSY = "输入指令", "正在工作，消息会排队到这一轮结束"
SEND, QUEUE, STOP = "发送", "排队发送", "中断"
NOW, ROW_NOW, WITHDRAW = "立即发送，加入正在进行的这一轮", "立即发送这条排队的消息", "撤回这条排队的消息"
DONE = {"status": "completed", "reusable": True}


class Starting(W.ScriptedDriver):
    def state(self):
        return SessionState(ready=False)


def choose(name):
    tap(MENU)
    find(CLOSE_MENU)
    time.sleep(0.5)
    tap(find(name, part=True, last=True))
    gone(CLOSE_MENU)
    time.sleep(0.5)


def choices_shown():
    """The language dialog names each language in that language."""
    tap(("语言", "Language"))
    found = bool(find("简体中文")) and shown("Follow system") and shown("English")
    shell("input keyevent BACK")
    find(SETTINGS)
    time.sleep(0.5)
    return found


def check_languages(codex):
    """Runs first, while the app still follows the emulator's English system."""
    check("英文系统默认显示英文", hint("Enter a prompt") and shown("Send") is False and shown("Add an image or file"))
    check("请求以 Accept-Language 说明英文", bool(ASKED) and all(value == "en" for _, value in ASKED))
    choose("Codex")
    typed("keep me")
    check("英文界面有草稿时显示发送", shown("Send"))
    open_settings()
    check("语言选项不翻译语言名", choices_shown())
    before = len(ASKED)
    switch_language("简体中文", "设置")
    check("切换后留在设置页并显示中文", shown("外观") and shown("语言") and not shown("Appearance"))
    check("切换后以中文重新同步", asked(before, "zh"))
    leave_settings()
    check("切换语言保留会话和草稿", prompt()["text"] == "keep me" and any("Codex" in n["text"] for n in nodes()))
    check("切换语言不发送任何命令", codex.performed.empty() and not any(path == "/api/control" for path, _ in ASKED))
    tap(prompt())
    shell("input keyevent KEYCODE_MOVE_END; input keyevent " + " ".join(["67"] * 7))
    check("清空草稿", hint("输入指令"))


def check_english_notifications(codex):
    choose("Grok")
    open_settings()
    tap("会话通知")
    tap("稍后")
    gone("让提醒在后台也能收到")
    check("中文常驻通知", bool(alert("会话通知已开启")))
    switch_language("English", "Settings")
    check("常驻通知随语言更换", bool(alert("Session notifications are on")) and not alert("会话通知已开启", timeout=0))
    channels = shell("dumpsys notification --noredact")
    check("通知类别随语言更名", "Needs approval or an answer" in channels and "等待批准或回答" not in channels)
    leave_settings()
    home()
    W.emit_ticket(codex, "n-english", "rm -rf dist", "approval")
    record = alerts().get(alert("rm -rf dist"), "")
    check("英文通知和操作", all(word in record for word in ("Waiting for approval", "Approve once", "Reject"))
          and "批准" not in record)
    shell("cmd statusbar expand-notifications")
    time.sleep(3)
    shot("en-notify-shade")
    shell("cmd statusbar collapse")
    shell("am start -W -n io.deskhelm.android/.MainActivity")
    open_settings()
    switch_language("简体中文", "设置")
    end = time.monotonic() + 10
    while "批准一次" not in record and time.monotonic() < end:
        time.sleep(0.5)
        record = alerts().get(alert("rm -rf dist"), "")
    check("已显示的通知改用新语言", "批准一次" in record and "Approve once" not in record)
    tap("会话通知")
    check("关闭通知", bool(alert("会话通知已开启", present=False)))
    codex.emit(F.REQUEST_RESOLVED, {"provider_ref": "n-english", "by": "native"})
    leave_settings()
    choose("Codex")
    check("切换语言和通知不发起新轮次", codex.performed.empty())


def check_english_screens(codex):
    """Every main screen in English, for reading its screenshots."""
    choose("Codex")
    open_settings()
    switch_language("English", "Settings")
    shot("en-settings")
    width, height = map(int, shell("wm size").split()[-1].split("x"))
    shell(f"input swipe {width // 2} {height * 3 // 4} {width // 2} {height // 4} 300")
    time.sleep(1)
    check("英文更新说明", shown("This version") and shown("Check for updates"))
    shot("en-settings-about")
    leave_settings()
    W.emit_ticket(codex, "e-approve", "npm run build", "approval")
    find("Approve once")
    check("英文审批卡片", shown("Reject") and shown("Approval needed"))
    shot("en-approval")
    codex.emit(F.REQUEST_RESOLVED, {"provider_ref": "e-approve", "by": "native"})
    codex.emit(
        F.REQUEST_OPENED,
        {"provider_ref": "e-ask", "kind": "input", "summary": "Codex", "answerable": True, "blocking": False,
         "expires_at": int(time.time() * 1000) + 3_600_000},
        {"questions": [
            {"id": "0", "title": "Which boards?", "options": [{"label": "A"}, {"label": "B"}], "other": True, "multi": True},
            {"id": "1", "title": "Which port?", "options": [], "other": True}]},
    )
    find("Submit answer")
    shot("en-question")
    tap(MENU)
    check("英文会话菜单", bool(find("Needs you")) and bool(find("Answer needed (2 questions)", part=True)))
    time.sleep(0.5)
    shot("en-menu")
    tap(find("Switch computer", part=True))
    find("Paired computers")
    time.sleep(0.5)
    shot("en-computers")
    tap("Pair another computer")
    find("Scan pairing QR code")
    time.sleep(0.5)
    tap("Paste pairing code")
    time.sleep(0.5)
    shell("input keyevent BACK") if "mInputShown=true" in shell("dumpsys input_method") else None
    shot("en-pair")
    shell("input keyevent BACK")
    find("Paired computers")
    shell("input keyevent BACK")
    find(CLOSE_MENU)
    shell("input keyevent BACK")
    gone(CLOSE_MENU)
    codex.emit(F.REQUEST_RESOLVED, {"provider_ref": "e-ask", "by": "native"})
    tap(find("GPT-5.5 Codex", part=True))
    find("Choose a model")
    shot("en-model")
    tap("GPT-5.5 Codex")
    find("Apply")
    shot("en-effort")
    shell("input keyevent BACK")
    gone("Apply")
    tap("Access: Read-only")
    find("Workspace write · Asks when needed")
    shot("en-access")
    tap("Full access · No approvals")
    find("Allow full access")
    shot("en-access-confirm")
    tap("Cancel")
    codex.emit(F.TURN_STARTED, {"turn_ref": "e1"})
    check("英文工作中提示", hint("Working. Queues until the turn ends"))
    codex.emit(F.AGENT, {"agent_ref": "e1", "status": "running"}, {"name": "Tests", "task": "Find the failing test"})
    find("subagent", part=True)
    typed("later one")
    shot("en-working")
    tap("Send to queue")
    find("Withdraw this queued message")
    shot("en-queued")
    tap("Withdraw this queued message")
    find("Send to queue")
    shell("input keyevent KEYCODE_MOVE_END; input keyevent " + " ".join(["67"] * 9))
    tap(find("subagent", part=True))
    find("Tests, Running")
    shot("en-subagents")
    shell("input keyevent BACK")
    codex.emit(F.AGENT, {"agent_ref": "e1", "status": "completed"}, {})
    codex.emit(F.TURN_TERMINAL, {**DONE, "turn_ref": "e1"})
    prompt()
    tap("New session")
    tap("demo")
    find("Choose an agent")
    shot("en-new-session")
    tap("Choose an agent")
    tap("Codex")
    find("Default · Read-only, asks when needed")
    shot("en-new-session-codex")
    shell("input keyevent BACK")
    prompt()
    open_settings()
    switch_language("简体中文", "设置")
    leave_settings()
    check("英文界面检查不留下命令", codex.performed.empty())


def check_subagents(codex):
    def agent(ref, status, **content):
        codex.emit(F.AGENT, {"agent_ref": ref, "status": status}, content)

    def say(ref, text):
        codex.emit(F.MESSAGE, {"message_ref": text, "role": "assistant", "phase": "complete", "agent_ref": ref}, {"text": text})

    check("没有子代理时不显示数量", not any("子代理" in n["text"] for n in nodes()))
    agent("s1", "running", name="检查测试", role="Explore", task="找出失败的测试")
    agent("s2", "running", name="整理文档")
    say("s1", "Sub first reply")
    codex.emit(F.TOOL, {"tool_ref": "st", "label": "command", "phase": "start", "agent_ref": "s1"}, {"text": "ls tests"})
    find("2 个子代理运行中")
    check("子代理内容不进主会话", not any("Sub first reply" in n["text"] for n in nodes()))
    tap("2 个子代理运行中")
    find("Sub first reply", part=True)
    check("子代理页显示标签、任务和只读记录", shown("检查测试，运行中") and shown("找出失败的测试"))
    say("s1", "Live reply")
    find("Live reply", part=True)
    shot("subagents")
    rotation = shell("settings get system accelerometer_rotation").strip()
    try:
        shell("settings put system accelerometer_rotation 0; settings put system user_rotation 1")
        time.sleep(2)
        find("Live reply", part=True)
        check("旋转后仍停在同一个子代理", shown("检查测试，运行中"))
        shot("subagents-landscape")
    finally:
        shell(f"settings put system user_rotation 0; settings put system accelerometer_rotation {rotation}")
        time.sleep(2)
    tap("整理文档，运行中")
    check("切换标签换到另一个子代理", gone("Sub first reply") and not shown("找出失败的测试"))
    agent("s1", "completed")
    agent("s2", "failed")
    find("整理文档，失败")
    shell("input keyevent BACK")
    find("子代理 2")
    screen = shell("wm size").split()[-1].split("x")
    width, height = int(screen[0]), int(screen[1])
    shell(f"input swipe {width * 3 // 4} {height // 2} {width // 4} {height // 2} 200")
    find("检查测试，已完成")
    check("左滑打开子代理页", True)
    time.sleep(0.6)
    shell(f"input swipe {width // 4} {height // 2} {width * 9 // 10} {height // 2} 200")
    check("右滑返回主会话，且不发送任何命令", bool(find("子代理 2")) and gone("检查测试，已完成") and codex.performed.empty())


def alerts():
    """This app's notifications in the shade: tag -> its record."""
    records = shell("dumpsys notification --noredact").split("NotificationRecord(")[1:]
    found = {}
    for record in records:
        head = record.split("\n", 1)[0]
        if "pkg=io.deskhelm.android" in head:
            found.setdefault(re.search(r" tag=(.*?) ", head)[1], record)
    return found


def alert(want, present=True, timeout=10):
    end = time.monotonic() + timeout
    while True:
        hit = next((tag for tag, record in alerts().items() if want in record), None)
        if bool(hit) == present:
            return hit or True
        if time.monotonic() > end:
            return None
        time.sleep(0.4)


def shade(want):
    """Taps an element of the opened notification shade."""
    shell("cmd statusbar expand-notifications")
    end = time.monotonic() + 12
    while time.monotonic() < end:
        shell(f"rm -f {DUMP}; uiautomator dump {DUMP}")
        raw = adb("exec-out", "cat", DUMP, check=False)
        found = [n.attrib for n in ET.fromstring(raw).iter("node") if want in (n.get("text") or "")] if raw.startswith(b"<?xml") else []
        if found:
            tap(found[0])
            return
        time.sleep(0.5)
    raise AssertionError(f"通知栏没有：{want}")


def home():
    """Leaves the app and waits until Android has stopped it, which can take some seconds."""
    shell("input keyevent HOME")
    end = time.monotonic() + 15
    while time.monotonic() < end:
        time.sleep(1)
        record = re.search(r"Hist [^\n]*io\.deskhelm\.android/\.MainActivity.*? state=(\w+)",
                           shell("dumpsys activity activities"), re.S)
        if not record or record[1] == "STOPPED":
            break
    time.sleep(1)


def check_notifications(codex, claude):
    def turn(name, text):
        codex.emit(F.TURN_STARTED, {"turn_ref": name})
        codex.emit(F.MESSAGE, {"message_ref": name + "-m", "role": "assistant", "phase": "complete"}, {"text": text})
        codex.emit(F.TURN_TERMINAL, {**DONE, "turn_ref": name})


    home()
    turn("quiet", "no watcher")
    time.sleep(2)
    check("默认关闭时没有通知和后台服务", not alerts())
    shell("am start -W -n io.deskhelm.android/.MainActivity")
    tap(next(n for n in nodes() if "菜单" in n["content-desc"] and n["clickable"] == "true"))
    tap("设置")
    check("说明关闭时退到后台会断开", bool(find("退到后台就会断开", part=True)))

    def answer(button):
        tap("会话通知")
        end = time.monotonic() + 8
        while time.monotonic() < end:
            shell(f"rm -f {DUMP}; uiautomator dump {DUMP}")
            raw = adb("exec-out", "cat", DUMP, check=False)
            ask = [n.attrib for n in ET.fromstring(raw).iter("node") if n.get("resource-id", "").endswith(button)]
            if ask:
                tap(ask[0])
                return
        raise AssertionError("没有出现系统授权框")

    answer("permission_deny_button")
    find("打开系统通知设置")
    check("系统拒绝时不开启，并给出系统设置入口", not alerts())
    home()
    # What the user does on the system's own page.
    shell("pm grant io.deskhelm.android android.permission.POST_NOTIFICATIONS")
    shell("am start -W -n io.deskhelm.android/.MainActivity")
    check("在系统设置中允许后，回到应用自动开启", bool(alert("会话通知已开启")))
    check("开启后用图示说明后台设置", bool(find("让提醒在后台也能收到")) and shown("去设置"))
    shot("notify-guide")
    tap("稍后")
    gone("让提醒在后台也能收到")
    tap(next(n for n in nodes() if "菜单" in n["content-desc"] and n["clickable"] == "true"))
    tap("设置")
    check("开关保持开启", next(n for n in nodes() if n["content-desc"] == "会话通知")["checked"] == "true")
    shot("notify-settings")
    shell("input keyevent BACK")
    time.sleep(1)
    shell("input keyevent BACK") if shown("关闭会话菜单") else None
    choose("Codex")
    turn("seen", "on screen")
    time.sleep(1.5)
    check("正在看的会话不提醒", not alert("这一轮已完成", timeout=0))
    home()
    turn("away", "All tests pass")
    check("后台时一轮结束会提醒", bool(alert("All tests pass")))
    codex.emit(F.TURN_STARTED, {"turn_ref": "next"})
    check("新一轮开始后撤下旧提醒", bool(alert("All tests pass", present=False)))
    W.emit_ticket(codex, "n-approve", "rm -rf build", "approval")
    tag = alert("rm -rf build")
    record = alerts().get(tag, "")
    check("等待批准会提醒并带操作", bool(tag) and "批准一次" in record and "拒绝" in record)
    try:
        shell("locksettings set-pin 1234; settings put secure lock_screen_show_notifications 1; "
              "settings put secure lock_screen_allow_private_notifications 0")
        shell("input keyevent SLEEP; sleep 1; input keyevent WAKEUP")
        time.sleep(2)
        shell(f"rm -f {DUMP}; uiautomator dump {DUMP}")
        locked = adb("exec-out", "cat", DUMP, check=False).decode(errors="replace")
        shot("notify-locked")
        check("锁屏只显示状态，不显示命令和操作", "等待批准" in locked and "rm -rf build" not in locked and "批准一次" not in locked)
    finally:
        shell("wm dismiss-keyguard; sleep 1; input text 1234; input keyevent ENTER; sleep 2; locksettings clear --old 1234; "
              "settings delete secure lock_screen_allow_private_notifications")
    shell("cmd statusbar expand-notifications")
    time.sleep(1.5)
    shot("notify-shade")
    shade("批准一次")
    decided = codex.take(E.RESPOND)
    check("在通知上批准只发送一次", decided["decision"] == "approve" and codex.performed.empty())
    codex.emit(F.REQUEST_RESOLVED, {"provider_ref": "n-approve", "by": "deskhelm"})
    check("处理后通知消失", bool(alert("rm -rf build", present=False)))
    W.emit_ticket(codex, "n-native", "git push", "approval")
    alert("git push")
    codex.emit(F.REQUEST_RESOLVED, {"provider_ref": "n-native", "by": "native"})
    check("电脑上处理后手机撤下通知", bool(alert("git push", present=False)) and codex.performed.empty())
    shell("cmd statusbar collapse")
    W.emit_ticket(codex, "n-ask", "Which branch?", "input")
    alert("Which branch?")
    shade("Which branch?")
    find("Which branch?", part=True)
    check("点开提问进入对应会话并撤下通知", bool(alert("Which branch?", present=False)) and shown("指令"))
    codex.emit(F.REQUEST_RESOLVED, {"provider_ref": "n-ask", "by": "native"})
    codex.emit(F.TURN_TERMINAL, {**DONE, "turn_ref": "next"})
    # Swiped away from the recent apps, only the service is left.
    home()
    task = re.search(r"Task\{\S+ #(\d+) [^\n]*io.deskhelm.android", shell("dumpsys activity activities"))
    shell(f"am stack remove {task[1]}") if task else None
    time.sleep(2)
    turn("gone", "Still connected")
    check("划掉应用后仍能提醒", bool(alert("Still connected")))
    shade("Still connected")
    check("从通知重新打开应用并看到最新内容", bool(find("Still connected", part=True)) and shown("指令") and not shown("回到最新消息"))
    shade("关闭通知")
    check("可从常驻通知关闭", bool(alert("会话通知已开启", present=False)))
    shell("cmd statusbar collapse")
    time.sleep(1)
    home()
    turn("off", "after off")
    time.sleep(2)
    check("关闭后不再提醒", not alerts())
    shell("am start -W -n io.deskhelm.android/.MainActivity")
    find("指令", timeout=20)


def run(codex, grok, claude, link):
    find("指令", timeout=20)
    if not any(n["text"] == "GPT-5.5 Codex" for n in nodes()):
        choose("Codex")
    find("GPT-5.5 Codex", part=True)
    check("idle: plain hint and no stop", hint(IDLE) and not shown(STOP))
    line = "5H N/A | Weekly 11% (1d19h)"
    codex.emit(F.STATUS_LINE, {}, {"text": line})
    find(line)
    shot("status-line")
    codex.emit(F.STATUS_LINE, {}, {"text": ""})
    check("状态栏原样显示并可清空", gone(line) and codex.performed.empty())
    from PIL import Image
    pattern = Image.new("RGB", (800, 600), "navy")
    pattern.paste("orange", (460, 0, 800, 600))
    png = BytesIO()
    pattern.save(png, "PNG")
    image = store_image(png.getvalue(), "test.png")
    codex.emit(F.MESSAGE, {"message_ref": "picture", "role": "assistant", "phase": "complete"},
               {"text": "图片", "images": [image]})
    tap(find("查看原图，test.png"))
    find("关闭")
    check("原图加载完成", gone("正在加载原图…") and not shown("图片已过期，请在电脑上查看"))
    rows = "content query --uri content://media/external/images/media --projection _id:_display_name:relative_path:is_pending"
    listed = lambda: set(re.findall(r"_id=(\d+), _display_name=(test[^,]*\.png), relative_path=Pictures/DeskHelm/, is_pending=0", shell(rows)))
    before = listed()
    tap("保存")
    find("已保存")
    shot("image")
    added = listed() - before
    check("保存一张图片到相册", len(added) == 1)
    saved = adb("exec-out", "content", "read", "--uri", f"content://media/external/images/media/{min(added)[0]}")
    check("保存的是原始文件", saved == png.getvalue())
    shell(f"content delete --uri content://media/external/images/media/{min(added)[0]}")
    check("保存不发送命令", codex.performed.empty())
    screen = Image.open(BytesIO(adb("exec-out", "screencap", "-p")))
    x, y = screen.width // 2, screen.height // 2
    click = f"input tap {x} {y}"
    drag = f"input swipe {x} {y} {x // 2} {y} 350"
    shell(click)
    check("单击原图回到会话", gone("关闭"))
    tap("查看原图，test.png")
    find("test.png")
    shell(drag)
    check("未放大时滑动关闭", gone("关闭"))
    tap("查看原图，test.png")
    find("test.png")
    shell(f"{click}; sleep 0.10; {click}")
    find("关闭")
    before = Image.open(BytesIO(adb("exec-out", "screencap", "-p")))
    check("双击放大", before.getpixel((x + x // 4, y)) != screen.getpixel((x + x // 4, y)))
    shell(drag)
    find("关闭")
    after = Image.open(BytesIO(adb("exec-out", "screencap", "-p")))
    check("放大后拖动平移", after.getpixel((x, y)) != before.getpixel((x, y)))
    shell("input keyevent BACK")
    check("关闭查看器不发起新轮次", gone("关闭") and codex.performed.empty())
    check_subagents(codex)
    check_notifications(codex, claude)
    check_english_notifications(codex)
    shot("1-idle")
    tap("访问权限：只读")
    tap("完全访问 · 免审批")
    tap("取消")
    check("取消切换不发送命令", shown("访问权限：只读") and codex.performed.empty())
    tap("访问权限：只读")
    tap("完全访问 · 免审批")
    tap("确认完全访问")
    change = codex.take(E.CONFIGURE)
    check("权限变更不夹带模型设置", change.get("access") == "full" and not {"model", "effort"}.intersection(change))
    check("派发回执不表示已生效", not shown("访问权限：完全访问"))
    codex.emit(F.CATALOG, content={"catalog": {**W.CATALOG, "access": "pending"}})
    check("等待厂商确认时不能重复切换", find("访问权限：等待确认")["enabled"] == "false")
    codex.emit(F.CATALOG, content={"catalog": {**W.CATALOG, "access": "full"}})
    tap("访问权限：完全访问")
    tap("只读 · 按需审批")
    check("当前会话可切回只读", codex.take(E.CONFIGURE).get("access") == "read-only")
    codex.emit(F.CATALOG, content={"catalog": W.CATALOG})
    find("访问权限：只读")
    tap(find("GPT-5.5 Codex", part=True))
    tap("GPT-5.5 Codex Mini")
    find("应用")
    shot("2-model")
    tap("应用")
    check("model switch reaches the session", codex.take(E.CONFIGURE).get("model") == "gpt-5.5-codex-mini")

    codex.emit(
        F.REQUEST_OPENED,
        {
            "provider_ref": "q1",
            "kind": "input",
            "summary": "Codex 在提问",
            "expires_at": int(time.time() * 1000) + 3_600_000,
            "answerable": True,
            "blocking": False,
        },
        {
            "questions": [
                {"id": "0", "title": "Which board?", "options": [{"label": "A"}, {"label": "B"}], "other": True}
            ]
        },
    )
    find("清除提问提醒")
    check("non-blocking question: no queue hint, no stop", hint(IDLE) and not shown(STOP))
    shot("3-question")
    typed("direct")
    check(
        "non-blocking question: send says send, no send-now", shown(SEND) and not shown(QUEUE) and not shown(NOW)
    )
    tap(SEND)
    got = codex.take(E.SUBMIT)
    check("non-blocking question: prompt starts a turn at once", got["text"] == "direct" and not got.get("steer"))
    W.user_message(codex, got["command_id"], "direct")
    codex.emit(F.TURN_STARTED, {"turn_ref": "t1"})
    check("working: queue hint and stop", hint(BUSY) and shown(STOP))

    check("工作中停用权限切换", find("访问权限：只读")["enabled"] == "false")
    typed("later one")
    check("working: send says queue, send-now offered", shown(QUEUE) and shown(NOW))
    tap(QUEUE)
    find(ROW_NOW)
    shot("4-queued")
    check("queued prompt waits by the composer", shown(WITHDRAW) and codex.performed.empty())
    tap(ROW_NOW)
    got = codex.take(E.SUBMIT)
    check("queued send-now steers", (got["text"], got.get("steer")) == ("later one", True))
    W.user_message(codex, got["command_id"], "later one")
    check("steered prompt leaves the queue", gone(ROW_NOW))
    check("a message shows when it was sent",
          any(re.fullmatch(r"\D{0,3}\d{1,2}:\d{2}\D{0,3}", n["text"]) for n in nodes()))
    typed("join in")
    tap(NOW)
    got = codex.take(E.SUBMIT)
    check("composer send-now steers", (got["text"], got.get("steer")) == ("join in", True))
    W.user_message(codex, got["command_id"], "join in")
    typed("take back")
    tap(QUEUE)
    tap(find(WITHDRAW))
    check("withdrawn prompt returns to the composer", hint("take back") and gone(WITHDRAW))
    shot("5-withdrawn")
    tap(STOP)
    codex.take(E.INTERRUPT)
    check("stop reaches the session", True)
    codex.emit(F.TURN_TERMINAL, {"status": "interrupted", "reusable": True, "turn_ref": "t1"}, {})
    check("interrupted: stop leaves, send returns", gone(STOP) and shown(SEND) and not shown(NOW))
    shot("6-interrupted")
    tap(SEND)
    got = codex.take(E.SUBMIT)
    W.user_message(codex, got["command_id"], "take back")
    codex.emit(F.TURN_STARTED, {"turn_ref": "t2"})
    codex.emit(F.TURN_TERMINAL, {**DONE, "turn_ref": "t2"}, {})

    link.suspend()
    check("disconnected: hint says reconnecting, no stop", hint("正在重连，暂时无法发送") and not shown(STOP))
    shot("7-reconnecting")
    link.bind(W.CODEX)
    check("reconnected: composer returns", hint(IDLE))

    choose("Grok")
    grok.emit(F.TURN_STARTED, {"turn_ref": "g1"})
    check("no steer or interrupt support: queue hint, no stop", hint(BUSY) and not shown(STOP))
    typed("wait here")
    check("no steer support: no send-now", shown(QUEUE) and not shown(NOW))
    tap(QUEUE)
    find(WITHDRAW)
    check("no steer support: queued row only withdraws", not shown(ROW_NOW))
    check("no configure support: no model control", not any("模型" in n["content-desc"] for n in nodes()))
    check("不支持权限切换时隐藏入口", not any("访问权限：" in n["content-desc"] for n in nodes()))
    shot("8-limited")
    grok.emit(F.TURN_TERMINAL, {**DONE, "turn_ref": "g1"}, {})
    check("queued prompt starts the next turn", grok.take(E.SUBMIT)["text"] == "wait here")
    choose("Claude")
    check("starting: says it queues, no stop", hint("正在启动，消息会先排队") and not shown(STOP))
    shot("9-starting")
    claude.emit(F.READY)
    catalog = {"model": "", "models": [], "access": "default"}
    claude.emit(F.CATALOG, content={"catalog": catalog})
    tap("访问权限：默认审批")
    check("Claude 不展示 Codex 沙箱", not shown("工作区写入 · 按需审批"))
    tap("完全访问 · 免审批")
    tap("确认完全访问")
    check("Claude 可开启完全访问", claude.take(E.CONFIGURE).get("access") == "full")
    claude.emit(F.CATALOG, content={"catalog": {**catalog, "access": "full"}})
    tap("访问权限：完全访问")
    tap("默认审批")
    check("Claude 可恢复默认审批", claude.take(E.CONFIGURE).get("access") == "default")
    check_english_screens(codex)


def main():
    global SHOTS
    parser = argparse.ArgumentParser(description="检查一次性模拟器中已安装的 DeskHelm，清除该应用数据。")
    parser.add_argument("--emulator", required=True)
    parser.add_argument("--reset-app", required=True, action="store_true")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    if not re.fullmatch(r"emulator-[0-9]+", args.emulator):
        parser.error("只允许 emulator-端口号")
    sdk = os.environ.get("ANDROID_HOME")
    ADB.extend([str(Path(sdk) / "platform-tools/adb") if sdk else "adb", "-s", args.emulator])
    if shell("getprop ro.kernel.qemu").strip() != "1":
        parser.error("设备不是 Android 模拟器")
    system = shell("getprop persist.sys.locale").strip() or shell("getprop ro.product.locale").strip()
    if not system.startswith("en"):
        parser.error("模拟器的系统语言须为英文")
    SHOTS = args.screenshots
    if SHOTS:
        SHOTS.mkdir(parents=True, exist_ok=True)
    ime = shell("settings get secure show_ime_with_hard_keyboard").strip()
    if ime not in {"null", "0", "1"}:
        parser.error("无法读取键盘设置")
    with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"XDG_RUNTIME_DIR": d}):
        path = Path(d) / "bridge.sock"
        bridge = W.BridgeServer(path, tick_seconds=0.05)
        bridge.start()
        codex = W.ScriptedDriver(
            W.capabilities(
                configure=frozenset({"model", "effort", "access"}),
                catalog=frozenset({"models"}),
                user_input=InputSupport.ANSWERABLE,
                prompt_attachment=True,
            )
        )
        grok = W.ScriptedDriver(W.capabilities(steer=False, interrupt=False))
        claude = Starting(W.capabilities(configure=frozenset({"access"}), catalog=frozenset({"models"})))
        links = [
            W.host(path, k, v)
            for k, v in ((W.CODEX, codex), (W.GROK, grok), (W.CLAUDE, claude))
        ]
        codex.emit(F.CATALOG, content={"catalog": W.CATALOG})
        terminal = Path(d) / "kitty"
        terminal.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "${0%/*}/started"\n')
        terminal.chmod(0o700)
        (Path(d) / "codex").symlink_to(terminal)
        (Path(d) / "claude").symlink_to(terminal)
        with patch.dict(os.environ, {"PATH": d}):
            web = W.WebSurface(path, host="127.0.0.1", port=0, access_token=W.TOKEN,
                               launch_projects=[f"demo={d}"])
        admit = web._admit

        def recorded(request):
            ASKED.append((request.path, request.headers.get("Accept-Language")))
            return admit(request)

        web._admit = recorded
        web.start()
        try:
            forwarded = False
            since = shell("date +%s").strip()
            adb("reverse", "--no-rebind", f"tcp:{web.port}", f"tcp:{web.port}")
            forwarded = True
            shell("cmd statusbar collapse")
            if shell("pm clear io.deskhelm.android").strip() != "Success":
                raise RuntimeError("无法清空测试应用，已停止检查")
            shell("settings put secure show_ime_with_hard_keyboard 0")
            shell("am start -W -n io.deskhelm.android/.MainActivity")
            time.sleep(2)
            if shown("Got it"):
                tap("Got it")
                time.sleep(0.5)
            shot("en-sign-in")
            tap("Use a connection link")
            time.sleep(0.5)
            tap(next(n for n in nodes() if n["class"].endswith("EditText")))
            shell(f"input text 'http://127.0.0.1:{web.port}/?token={W.TOKEN}'")
            tap(find("Connect", last=True))
            find("Prompt", timeout=20)
            check_languages(codex)
            run(codex, grok, claude, links[0])
            tap("新建会话")
            tap("demo")
            tap("选择 Agent")
            tap("Claude Code")
            tap("默认审批")
            tap("完全访问 · 免审批")
            tap("创建会话")
            tap("取消")
            check("取消 Claude 完全访问不启动进程", not (Path(d) / "started").exists())
            tap("Claude Code")
            tap("Codex")
            tap("默认 · 只读沙箱，按需审批")
            tap("完全访问 · 免审批")
            tap("创建会话")
            tap("取消")
            record = Path(d) / "started"
            check("取消完全访问不启动进程", not record.exists())
            tap("创建会话")
            tap("确认完全访问")
            find("正在等待主机…")
            check("确认后才以完全访问启动空会话", record.read_text().splitlines()[-2:] == ["--yolo", "--prepare-empty-thread"])
        finally:
            web.close()
            for link in links:
                link.close()
            bridge.close()
            if forwarded:
                adb("reverse", "--remove", f"tcp:{web.port}", check=False)
            adb("shell", "rm", "-f", DUMP, check=False)
            shell(
                "settings delete secure show_ime_with_hard_keyboard"
                if ime == "null"
                else f"settings put secure show_ime_with_hard_keyboard {ime}"
            )
    check(
        "the app did not crash",
        "io.deskhelm.android"
        not in adb("logcat", "-d", "-b", "crash", "-T", since + ".000").decode(errors="replace"),
    )
    print("RESULT", "ok" if not check.failures else check.failures)
    return bool(check.failures)


if __name__ == "__main__":
    sys.exit(main())
