// The page's words. The shared tables arrive with each snapshot from
// deskhelm_client/texts.py, so they have one copy; the page keeps only words
// of its own. The server's message for a command result wins when it sends one.

import { LOCALE, t } from "./i18n.js";

const words = { result: {}, activity: {}, outcome: {}, failure: {}, resolution: {}, tool: {}, tool_status: {}, queue: {} };

export function setWords(shared) {
  if (!shared || typeof shared !== "object") return;
  for (const name of Object.keys(words)) {
    if (shared[name] && typeof shared[name] === "object") words[name] = shared[name];
  }
}

// Codes only this page reports.
const PAGE_RESULT_TEXT = {
  request_lost: t("页面没有收到回应，结果未知"),
  invalid_control_request: t("这个操作无法发送"),
  too_many_clients: t("打开这个页面的客户端太多"),
  invalid_catalog_request: t("这个请求无法发送"),
};

// The command may still have reached the agent.
export const UNKNOWN_OUTCOMES = new Set(["dispatch_failed", "connection_lost", "timeout", "request_lost"]);

export const NOTICE_TEXT = {
  bridge_unavailable: t("DeskHelm 没有连上 Bridge，正在重试。"),
  bridge_restarted: t("Bridge 已重启，之前的活动不会补上。"),
  too_many_sessions: t("会话太多，有的会话没有显示活动。"),
};


const TOOL_ICONS = {
  command: "terminal",
  file_change: "file",
  web_search: "globe",
  mcp: "plug",
};

export function toolWord(kind) {
  return words.tool[kind] || kind || t("工具");
}

// How a tool item stands, with its exit code when it failed with one.
export function toolStatusText(item) {
  const said = words.tool_status;
  if (item.status === "failed" && Number.isInteger(item.exit_code)) {
    return (said.exit || "").replace("{code}", String(item.exit_code));
  }
  return said[item.status] || item.status || "";
}

// A queued prompt waits for its turn, or says why it was not sent (ADR 0059).
export function queueText(item) {
  return words.queue[item.status === "failed" ? item.outcome : "queued"] || "";
}

export function toolIcon(kind) {
  if (TOOL_ICONS[kind]) return TOOL_ICONS[kind];
  const name = String(kind || "").toLowerCase();
  if (/bash|shell|exec|terminal|run/.test(name)) return "terminal";
  if (/edit|write|file|patch|read/.test(name)) return "file";
  if (/search|fetch|web/.test(name)) return "globe";
  return "tool";
}

export const MCP_STATUS = {
  notStarted: t("未启动"),
  starting: t("启动中"),
  connected: t("已连接"),
  authenticationRequired: t("需要登录"),
  failed: t("失败"),
  cancelled: t("已取消"),
  disabled: t("已停用"),
  unknown: t("未知"),
};

export const EFFORT_TEXT = {
  minimal: t("极低"),
  none: t("无"),
  low: t("低"),
  medium: t("中"),
  high: t("高"),
  xhigh: t("很高"),
  max: t("最高"),
};

export function resultText(payload, ok) {
  if (payload && typeof payload.message === "string" && payload.message) return payload.message;
  const code = payload && (payload.code || payload.error);
  return words.result[code] || PAGE_RESULT_TEXT[code] || (ok ? t("已发送") : t("没有完成"));
}

const LAST_TURN_TEXT = { completed: t("已完成"), interrupted: t("已中断"), failed: t("失败") };

export function presenceOnly(session) {
  return session?.activity === "observed" || session?.capabilities?.presence_only === true;
}

// What the workstation says the session can take now (ADR 0055).
export function actionOf(session, name) {
  return session?.actions?.[name] || { state: "unavailable", reason: "unsupported" };
}

export function activityText(session) {
  if (!session) return "";
  if (presenceOnly(session)) return words.activity.observed || t("仅发现");
  if (session.lifecycle === "disconnected") return t("正在重连");
  // An idle session says how its last turn ended.
  const ended = session.activity === "idle" && session.outcome ? LAST_TURN_TEXT[session.outcome.status] : "";
  return ended || words.activity[session.activity] || session.activity || "";
}

// The state with a failed turn's reason, for places with room to say it.
export function activityDetail(session) {
  const text = activityText(session);
  const outcome = session && session.activity === "idle" ? session.outcome : null;
  const reason = outcome && outcome.status === "failed" ? words.failure[outcome.failure] : "";
  return reason ? t("{text}：{reason}", { text, reason }) : text;
}

// One tone per state, shared by the sidebar, the header, and the dot.
export function activityTone(session) {
  if (!session || session.lifecycle === "disconnected") return "off";
  if (presenceOnly(session)) return "muted";
  if (session.approvals && session.approvals.some((ticket) => ticket.kind === "approval")) return "warn";
  if (session.activity === "waiting_approval" || session.activity === "waiting_input") return "warn";
  if (session.activity === "working" || session.activity === "starting") return "busy";
  if (session.outcome && session.outcome.status === "failed") return "danger";
  return "ok";
}

export function outcomeText(item) {
  const text = words.outcome[item.status] || "";
  const failure = words.failure[item.code] || "";
  return failure ? t("{text}：{reason}", { text, reason: failure }) : text;
}

// How an approval item ended, as deskhelm_client.texts.resolution_text says it.
export function resolutionText(item, expired) {
  const said = words.resolution;
  const question = item.type === "input";
  if (item.resolution === "deskhelm") {
    const text = said[question ? "answered" : item.decision === "reject" ? "reject" : "approve"] || "";
    return item.uncertain ? t("{text}，{reason}", { text, reason: said.uncertain || "" }) : text;
  }
  if (question && item.resolution === "native") return said.answered_native || "";
  return said[item.resolution] || (expired ? said.expired || "" : t("已结束"));
}

export function relativeTime(ms, now = Date.now()) {
  if (!ms) return "";
  const seconds = Math.max(0, Math.round((now - ms) / 1000));
  if (seconds < 45) return t("刚刚");
  if (seconds < 3600) return t("{n} 分钟前", { n: Math.round(seconds / 60) });
  if (seconds < 86400) return t("{n} 小时前", { n: Math.round(seconds / 3600) });
  return new Date(ms).toLocaleDateString(LOCALE, { month: "short", day: "numeric" });
}

// When a message was sent: the time today, with its date on any other day.
export function messageTime(ms, now = Date.now()) {
  const date = new Date(ms);
  const today = new Date(now);
  const time = { hour: "2-digit", minute: "2-digit", hourCycle: "h23" };
  if (date.toDateString() === today.toDateString()) return date.toLocaleTimeString(LOCALE, time);
  const year = date.getFullYear() === today.getFullYear() ? {} : { year: "numeric" };
  return date.toLocaleString(LOCALE, { ...year, month: "short", day: "numeric", ...time });
}

export function countdown(expiresAt, now = Date.now()) {
  const seconds = Math.max(0, Math.ceil((expiresAt - now) / 1000));
  if (seconds <= 0) return t("已过期");
  if (seconds < 60) return t("{n} 秒内有效", { n: seconds });
  return t("{n} 分钟内有效", { n: Math.ceil(seconds / 60) });
}

// A subagent's tone and word by status.
export const AGENT_STATUS = {
  running: ["busy", t("运行中")],
  completed: ["ok", t("已完成")],
  failed: ["danger", t("失败")],
  interrupted: ["muted", t("已中断")],
};

export function agentName(agent) {
  return agent.name || agent.role || t("子代理");
}

export function agentCount(session) {
  const agents = session && session.agents || [];
  const running = agents.filter((agent) => agent.status === "running").length;
  if (running) return t("{n} 个子代理运行中", { n: running });
  return agents.length ? t("子代理 {n}", { n: agents.length }) : "";
}

export function historyHint(session) {
  if (session && session.agent_id === "codex") return t("这里显示这个会话最近的活动。更早的对话仍在 Codex 里。");
  return t("这里显示这个会话最近的活动，更早的内容不会保留。");
}

export function capabilityWords(matrix) {
  if (!matrix) return [];
  const words = [];
  words.push(matrix.steer ? t("工作中的指令会排队，也可立即发送") : t("工作中的指令会排队"));
  if (matrix.interrupt) words.push(t("可中断"));
  const approvals = { answerable: t("批准可在这里回答"), notify_only: t("批准只做提示") };
  if (approvals[matrix.approvals]) words.push(approvals[matrix.approvals]);
  const input = { answerable: t("提问可在这里回答"), native_ui: t("提问在原界面回答") };
  if (input[matrix.user_input]) words.push(input[matrix.user_input]);
  if (matrix.resume) words.push(t("可恢复"));
  if (Array.isArray(matrix.configure) && matrix.configure.length) words.push(t("可切换模型"));
  return words;
}
