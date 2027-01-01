// The session list: sessions waiting for the user first, the others grouped by
// project, in the order they opened, so a row stays where it was while agents
// work. Each session keeps one row that is updated in place, so a streaming
// reply never replaces the button under the pointer.

import { copyText, h, icon } from "../dom.js";
import { agentLogo } from "../logos.js";
import { activityText, activityTone, presenceOnly, relativeTime } from "../text.js";
import { t } from "../i18n.js";

function discoveredHint(session) {
  if (session.session_info && session.session_info.mode === "background") return t("仅发现后台会话，未接入消息和控制。请在电脑的 Claude Agent View 中继续。");
  switch (session.agent_id) {
    case "codex": return t("先在电脑上运行 deskhelm，再启动 Codex。");
    case "claude": return t("先在电脑上运行 deskhelm，再启动 Claude。");
    case "grok": return t("在电脑上运行 deskhelm agent grok 启动 Grok。");
    default: return t("请在电脑上通过 DeskHelm 启动 Agent。");
  }
}

function setText(node, text) {
  if (node.textContent !== text) node.textContent = text;
}

// The group above the projects; no project id can equal it.
const WAITING = "\u0000waiting";

export function mountSidebar(store, root, actions) {
  const list = root.querySelector("#session-list");
  const search = root.querySelector("#search");
  const connection = root.querySelector("#connection");
  const prefs = root.querySelector("#prefs");
  const rows = new Map();
  const layouts = new Map();
  const managedRows = h("div");
  const presenceRows = h("div");
  const presenceCount = h("span", { class: "presence-count" });
  const presence = h("details", { class: "presence-section", hidden: true },
    h("summary", {}, icon("chevron"), t("仅发现"), presenceCount), presenceRows);
  const hintMessage = h("p");
  const handoffMessage = h("p");
  const hintCommand = h("code");
  const copyCommand = h("button", { class: "button ghost", type: "button", text: t("复制命令") });
  const handoff = h("details", { class: "presence-handoff", hidden: true },
    h("summary", {}, icon("chevron"), t("如何继续原对话？")), handoffMessage, hintCommand, copyCommand);
  handoff.addEventListener("toggle", () => {
    if (handoff.open) handoff.scrollIntoView({ block: "nearest" });
  });
  const presenceHint = h("div", { class: "presence-hint" }, hintMessage, handoff);
  let hintKey = null;
  let frame = 0;

  list.append(managedRows, presence);
  presence.addEventListener("toggle", () => {
    if (presence.open) return;
    hintKey = null;
    presenceHint.remove();
  });
  copyCommand.addEventListener("click", async () => {
    const command = hintCommand.textContent;
    if (await copyText(command)) {
      actions.announce(t("已复制命令"));
    } else if (command === hintCommand.textContent) {
      const selection = window.getSelection();
      const range = document.createRange();
      range.selectNodeContents(hintCommand);
      selection.removeAllRanges();
      selection.addRange(range);
      actions.announce(t("已选中命令，可手动复制。"));
    }
  });
  search.addEventListener("input", () => store.setSearch(search.value.trim().toLowerCase()));
  root.querySelector("#collapse-sidebar").addEventListener("click", actions.toggleSidebar);
  document.addEventListener("pointerdown", (event) => {
    if (prefs.open && !prefs.contains(event.target)) prefs.open = false;
  });
  prefs.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || !prefs.open) return;
    event.stopPropagation();
    prefs.open = false;
    prefs.querySelector("summary").focus();
  });
  root.querySelector("#close-sidebar").addEventListener("click", () => store.setUi("drawer", false));

  function matches(session) {
    const query = store.state.search;
    if (!query) return true;
    const words = [session.label, session.project_id, session.session_id, session.preview, session.runtime.name];
    return words.join(" ").toLowerCase().includes(query);
  }

  function showPresenceHint(session) {
    const details = session.terminal_handoff;
    const hasCommand = typeof details?.command === "string" && details.command
      && typeof details.message === "string" && details.message;
    const message = discoveredHint(session);
    setText(hintMessage, message);
    if (!hasCommand || hintCommand.textContent !== details.command) handoff.open = false;
    setText(handoffMessage, hasCommand ? details.message : "");
    setText(hintCommand, hasCommand ? details.command : "");
    handoff.hidden = !hasCommand;
    const button = rows.get(session.key).button;
    if (button.nextSibling !== presenceHint) button.after(presenceHint);
    return message;
  }

  function activate(key) {
    const session = store.state.sessions.get(key);
    if (!session) return;
    if (presenceOnly(session)) {
      if (hintKey !== key) handoff.open = false;
      hintKey = key;
      const message = showPresenceHint(session);
      presenceHint.scrollIntoView({ block: "nearest" });
      actions.announce(message);
      return;
    }
    store.select(key);
    store.setUi("drawer", false);
  }

  function makeRow(key) {
    const row = {
      logo: h("span", { class: "session-logo" }),
      name: h("span", { class: "session-name" }),
      focus: h("span", { class: "focus-mark", title: t("语音对这个会话说话") }, icon("mic")),
      unseen: h("span", { class: "unseen", title: t("有新的活动") }),
      time: h("span", { class: "session-time" }),
      state: h("span", { class: "state" }),
      preview: h("span", { class: "session-preview" }),
      badge: h("span", { class: "badge" }),
    };
    row.button = h(
      "button",
      { class: "session", type: "button", dataset: { key }, on: { click: () => activate(key) } },
      row.logo,
      h(
        "span",
        { class: "session-main" },
        h("span", { class: "session-top" }, row.name, row.focus, row.unseen, row.time),
        h("span", { class: "session-sub" }, row.state, row.preview),
      ),
      row.badge,
    );
    rows.set(key, row);
    return row;
  }

  // Waits for the user's decision or answer, here or at the terminal.
  function needsUser(session) {
    return !presenceOnly(session) && session.lifecycle === "active"
      && (session.attention || session.approvals.some((ticket) => ticket.expires_at > Date.now()));
  }

  function fill(session) {
    const row = rows.get(session.key) || makeRow(session.key);
    const observed = presenceOnly(session);
    const approvals = observed ? 0 : session.approvals.filter((ticket) => ticket.kind === "approval").length;
    row.button.className = session.lifecycle === "active" ? "session" : "session is-off";
    if (session.key === store.state.selected) row.button.setAttribute("aria-current", "true");
    else row.button.removeAttribute("aria-current");
    const mark = `${session.agent_id}:${session.label}`;
    if (row.mark !== mark) {
      row.mark = mark;
      row.logo.replaceChildren(agentLogo(session.agent_id, session.label));
    }
    // The collapsed sidebar shows only the logo with this tone.
    row.logo.dataset.tone = observed ? "off" : activityTone(session);
    row.button.title = `${session.label} · ${session.project_id}\n${activityText(session)}`;
    // Above the project groups a row names its own project.
    setText(row.name, needsUser(session) ? `${session.label} · ${session.project_id}` : session.label);
    row.focus.hidden = observed || store.state.focus !== session.key;
    row.unseen.hidden = observed || !store.unseen(session);
    row.time.hidden = observed;
    row.time.dataset.time = String(session.updated_at || 0);
    setText(row.time, relativeTime(session.updated_at));
    row.state.className = `state tone-${activityTone(session)}`;
    setText(row.state, activityText(session));
    const preview = observed ? session.session_id.slice(-8) : session.preview || "";
    setText(row.preview, preview);
    row.preview.hidden = !preview;
    row.badge.hidden = !approvals;
    setText(row.badge, String(approvals));
    row.badge.title = t("{n} 个待批准", { n: approvals });
    return row.button;
  }

  function renderRows(container, sessions, empty = "") {
    const groups = new Map();
    const waiting = sessions.filter(needsUser);
    for (const session of sessions) {
      if (waiting.includes(session)) continue;
      if (!groups.has(session.project_id)) groups.set(session.project_id, []);
      groups.get(session.project_id).push(session);
    }
    const ordered = [...groups].sort(([a], [b]) => a.localeCompare(b));
    if (waiting.length) ordered.unshift([WAITING, waiting]);
    const signature = JSON.stringify([empty, ordered.map(([project, members]) => [project, members.map((session) => session.key)])]);
    if (signature === layouts.get(container)) {
      for (const [, members] of ordered) members.forEach(fill);
    } else {
      layouts.set(container, signature);
      const focused = container.contains(document.activeElement) ? document.activeElement : null;
      const nodes = [];
      if (empty) nodes.push(h("p", { class: "list-empty", text: empty }));
      for (const [project, members] of ordered) {
        nodes.push(h("div", { class: "group" },
          h("div", { class: project === WAITING ? "group-title tone-warn" : "group-title", text: project === WAITING ? t("需要处理") : project }),
          members.map(fill)));
      }
      container.replaceChildren(...nodes);
      // A row that moves between groups keeps the keyboard focus.
      if (focused && focused.isConnected) focused.focus({ preventScroll: true });
    }
  }

  function render() {
    frame = 0;
    const { state } = store;
    const managed = [];
    const observed = [];
    const sessions = [...state.sessions.values()].sort((a, b) => a.opened_at - b.opened_at || a.key.localeCompare(b.key));
    for (const session of sessions) {
      if (matches(session)) (presenceOnly(session) ? observed : managed).push(session);
    }
    for (const key of rows.keys()) if (!state.sessions.has(key)) rows.delete(key);

    let empty = "";
    if (!sessions.length) empty = t("还没有会话");
    else if (!managed.length && !observed.length) empty = t("没有匹配的会话");
    else if (!managed.length && !state.search) empty = t("还没有可交互的会话");
    renderRows(managedRows, managed, empty);
    renderRows(presenceRows, observed);
    presence.hidden = !observed.length;
    setText(presenceCount, t("（{n}）", { n: observed.length }));
    const observedHint = observed.find((session) => session.key === hintKey);
    if (observedHint) {
      showPresenceHint(observedHint);
    } else {
      hintKey = null;
      presenceHint.remove();
    }
    renderConnection();
  }

  function renderConnection() {
    const { state } = store;
    let tone = "ok";
    let text = t("已连接 · {n} 个会话", { n: state.sessions.size });
    if (state.stream === "connecting") [tone, text] = ["busy", t("正在连接")];
    else if (state.stream === "signed_out") [tone, text] = ["danger", t("需要重新登录")];
    else if (state.stream === "lost") [tone, text] = ["danger", t("页面已断开，正在重连")];
    else if (!state.connected) [tone, text] = ["warn", t("没有连上 Bridge")];
    connection.replaceChildren(h("span", { class: `dot tone-${tone}` }), h("span", { text }));
  }

  const schedule = () => { if (!frame) frame = requestAnimationFrame(render); };
  for (const topic of ["snapshot", "sessions", "selection", "search"]) store.on(topic, schedule);
  // A streamed reply changes one row's preview and time; a search may hide it.
  const changed = new Set();
  let rowFrame = 0;
  store.on("preview", (key) => {
    if (store.state.search) {
      schedule();
      return;
    }
    changed.add(key);
    if (rowFrame) return;
    rowFrame = requestAnimationFrame(() => {
      rowFrame = 0;
      for (const changedKey of changed) {
        const session = store.state.sessions.get(changedKey);
        if (session && rows.has(changedKey)) fill(session);
      }
      changed.clear();
    });
  });
  store.on("connection", renderConnection);
  render();
}
