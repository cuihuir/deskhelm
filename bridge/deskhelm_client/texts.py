"""The one copy of the words surfaces show or speak for Bridge outcomes."""

from __future__ import annotations

from typing import Any

from deskhelm_protocol.language import tr

RESULT_TEXT = {
    "focused": "已聚焦这个会话",
    "dispatched": "已交给 Agent",
    "expired": "这个操作已过期",
    "issuer_mismatch": "操作来源不匹配",
    "invalid_command": "这个操作无法发送",
    "idempotency_conflict": "重复的操作冲突",
    "idempotency_capacity": "操作记录已满，请稍后再试",
    "target_not_found": "找不到这个会话",
    "target_inactive": "这个会话不在活动状态",
    "not_permitted": "这里不能发出这个操作",
    "unsupported": "这个 Agent 不支持这个操作",
    "approval_not_found": "找不到这条批准请求",
    "approval_already_decided": "这条批准已经处理过",
    "undelivered": "Agent 当前无法接收这个操作",
    "dispatch_failed": "操作可能没有完成，请查看 Agent",
    "queued": "已排队，这一轮结束后发送",
    "withdrawn": "已撤回",
    "dismissed": "已手动处理，未发送回答",
    "queue_full": "排队的消息已满，请等这一轮结束",
    "prompt_not_queued": "这条消息已经发出，或不在队列里",
    # Codes the client itself reports.
    "bridge_unavailable": "Bridge 暂时不可用",
    "connection_lost": "与 Bridge 的连接中断，结果未知",
    "timeout": "Bridge 没有及时回应，结果未知",
    "client_busy": "操作太多，请稍后再试",
    "invalid_attachment": "附件或文件名无效，请重新选择",
    "attachment_too_large": "附件超过 8 MiB，请选择较小的文件",
    "attachment_storage_full": "电脑上的附件暂存空间已满",
    "attachment_unavailable": "电脑无法暂存这个附件",
    "upload_busy": "电脑正在接收其他附件，请稍后再试",
    "upload_timeout": "附件上传超时，请检查连接",
}

# A queued prompt's state; the other keys word why one was not sent.
QUEUE_TEXT = {
    "queued": "排队中 · 这一轮结束后发送",
    "undelivered": "没有发出：Agent 一直无法接收",
    "unsupported": "没有发出：Agent 不支持",
    "unknown": "发送结果未知，请查看 Agent",
}

ACTIVITY_TEXT = {
    "starting": "启动中",
    "idle": "空闲",
    "working": "工作中",
    "waiting_approval": "等待批准",
    "waiting_input": "等待输入",
    "observed": "仅发现",
}

OUTCOME_TEXT = {
    "completed": "这一轮已完成",
    "interrupted": "这一轮已中断",
    "failed": "这一轮失败",
}

FAILURE_TEXT = {
    "provider": "Agent 报告了错误",
    "usage_limit": "用量已到上限",
    "auth": "需要重新登录",
    "protocol": "Agent 的回应无法识别",
    "transport_lost": "与 Agent 的连接中断",
    "process_exit": "Agent 进程已退出",
    "timeout": "Agent 没有及时回应",
}


# How an approval ended; "uncertain" follows a decision whose delivery is unknown.
RESOLUTION_TEXT = {
    "approve": "已批准",
    "reject": "已拒绝",
    "answered": "已回答",
    "dismissed": "已手动处理",
    "answered_native": "已在 Agent 里回答",
    "native": "已在 Agent 里处理",
    "cancelled": "已取消",
    "expired": "已过期",
    "uncertain": "结果未知",
}

TOOL_TEXT = {
    "command": "命令",
    "file_change": "修改文件",
    "web_search": "搜索",
    "mcp": "MCP",
    "tool": "工具",
}

# A tool item's status; "exit" words a failure that has an exit code.
TOOL_STATUS_TEXT = {
    "running": "运行中",
    "done": "完成",
    "failed": "失败",
    "exit": "退出码 {code}",
    "declined": "已拒绝",
    "stopped": "已停止",
}

_AGENT_LABELS = {"codex": "Codex", "claude": "Claude", "grok": "Grok"}


def result_text(code: str, lang: str | None = None) -> str:
    return tr(RESULT_TEXT.get(code, code), lang)


def activity_text(view: dict[str, Any], lang: str | None = None) -> str:
    if presence_only(view):
        return tr(ACTIVITY_TEXT["observed"], lang)
    if view.get("lifecycle") == "disconnected":
        return tr("正在重连", lang)
    return tr(ACTIVITY_TEXT.get(str(view.get("activity")), str(view.get("activity") or "")), lang)


def presence_only(view: dict[str, Any]) -> bool:
    return view.get("activity") == "observed" or (view.get("capabilities") or {}).get("presence_only") is True


def outcome_text(outcome: dict[str, Any] | None) -> str:
    if not outcome:
        return ""
    text = tr(OUTCOME_TEXT.get(str(outcome.get("status")), ""))
    failure = tr(FAILURE_TEXT.get(str(outcome.get("failure") or ""), ""))
    return tr("{text}：{reason}", text=text, reason=failure) if text and failure else text


def tool_text(kind: str) -> str:
    """A tool's fixed kind in words; a vendor's bare tool name stays as it is."""
    return tr(TOOL_TEXT[kind or "tool"]) if (kind or "tool") in TOOL_TEXT else kind


def tool_status_text(item: dict[str, Any]) -> str:
    """How a transcript tool item stands, with its exit code when it failed with one."""
    status = str(item.get("status") or "")
    if status == "failed" and isinstance(item.get("exit_code"), int):
        return tr(TOOL_STATUS_TEXT["exit"], code=item["exit_code"])
    return tr(TOOL_STATUS_TEXT.get(status, status))


def resolution_text(item: dict[str, Any]) -> str:
    """How a transcript approval or question item ended, or "" while that is unknown."""
    resolution = str(item.get("resolution") or "")
    question = item.get("type") == "input"
    if resolution == "deskhelm":
        text = tr(RESOLUTION_TEXT["answered" if question else "reject" if item.get("decision") == "reject" else "approve"])
        return tr("{text}，{reason}", text=text, reason=tr(RESOLUTION_TEXT["uncertain"])) if item.get("uncertain") else text
    if question and resolution == "native":
        return tr(RESOLUTION_TEXT["answered_native"])
    return tr(RESOLUTION_TEXT.get(resolution, ""))


def agent_label(agent_id: str, runtime_name: str = "") -> str:
    return _AGENT_LABELS.get(agent_id) or runtime_name or agent_id
