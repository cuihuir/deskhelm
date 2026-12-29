// The subagents of the selected session, beside its conversation: a tab for
// each, and the chosen one's own transcript, read only (ADR 0074). Only an
// open tab holds a stream, so looking never costs the page's own stream.

import { openAgentStream } from "../api.js";
import { h, icon } from "../dom.js";
import { patchItems, storageGet, storageSet } from "../store.js";
import { AGENT_STATUS, agentName } from "../text.js";
import { mountTranscript } from "./transcript.js";
import { t } from "../i18n.js";

const WIDTH_KEY = "deskhelm-web-agents-width";
const MIN_WIDTH = 360;
const MIN_MAIN = 420;
const STEP = 32;

// What a transcript view reads of a store, for one subagent. It can control nothing.
function readOnlyStore(key) {
  const listeners = new Map();
  let items = new Map();
  let view = null;
  const emit = (topic, detail) => {
    for (const listener of listeners.get(topic) || []) listener(detail);
  };
  return {
    state: { selected: key, epoch: "", sessions: new Map(), pending: new Map(), deciding: new Set(), acting: new Set() },
    on(topic, listener) {
      if (!listeners.has(topic)) listeners.set(topic, new Set());
      listeners.get(topic).add(listener);
    },
    selected: () => view,
    items: () => items,
    canControl: () => false,
    show(session, agent) {
      const before = view && view.activity;
      view = { key, agent_id: session.agent_id, lifecycle: session.lifecycle, approvals: [], attention: false,
        activity: agent.status === "running" ? "working" : "idle" };
      this.state.sessions.set(key, view);
      if (before && before !== view.activity) emit("sessions");
    },
    load(list) {
      items = new Map(list.map((item) => [item.id, item]));
      emit("snapshot");
    },
    patch(payload) {
      emit("patch", { key, op: payload.op, id: patchItems(items, payload) });
    },
  };
}

export function mountAgents(store, root, actions) {
  const app = document.getElementById("app");
  const tabs = h("div", { class: "agent-tabs", role: "tablist", "aria-label": t("子代理") });
  const about = h("details", { class: "agent-task" }, h("summary", { text: t("任务说明") }), h("p", { dir: "auto" }));
  const notice = h("p", { class: "hint agent-notice", role: "status", hidden: true });
  const stage = h("div", { class: "stage", id: "agent-stage", role: "tabpanel" });
  const grip = h("div", { class: "agents-grip", role: "separator", tabIndex: 0, "aria-orientation": "vertical",
    "aria-label": t("调整子代理面板宽度"), title: t("拖动调整宽度，双击恢复") });
  const close = h("button", { class: "icon-button", type: "button", title: t("关闭"), "aria-label": t("关闭子代理"),
    on: { click: () => hide() } }, icon("close"));
  root.replaceChildren(grip, h("header", { class: "agents-head" }, tabs, close), about, notice, stage);

  let chosen = "";
  let shown = ""; // the session and subagent whose stream is open
  let view = null;
  let stream = null;
  let opener = null;

  function agents() {
    const session = store.selected();
    // Those still running first; each group keeps the order they started in.
    return [...(session && session.agents || [])].sort((a, b) => (b.status === "running") - (a.status === "running"));
  }

  function hide() {
    store.setUi("agents", false);
    if (opener && opener.isConnected) opener.focus();
  }

  function stop() {
    if (stream) stream.close();
    stream = view = null;
    shown = "";
    stage.replaceChildren();
  }

  function open(session, agent) {
    stop();
    shown = `${session.key}\n${agent.ref}`;
    const scroller = h("div", { class: "scroller" });
    const list = h("div", { class: "transcript", role: "region", "aria-label": t("{name} 的记录", { name: agentName(agent) }) });
    const jump = h("button", { class: "jump", type: "button", hidden: true }, icon("down"), t("最新"));
    scroller.append(list);
    stage.replaceChildren(scroller, jump);
    const current = readOnlyStore(session.key);
    view = current;
    current.show(session, agent);
    notice.hidden = false;
    notice.textContent = t("正在读取…");
    let mounted = false;
    stream = openAgentStream(session.key, agent.ref, {
      snapshot(items) {
        notice.hidden = true;
        current.load(items);
        if (!mounted) mountTranscript(current, { scroller, root: list, jump }, { announce() {} });
        mounted = true;
      },
      patch: (payload) => current.patch(payload),
      lost() {
        notice.hidden = false;
        notice.textContent = t("暂时读不到这个子代理的记录，正在重试…");
      },
    });
  }

  function tab(agent, selected) {
    const [tone, word] = AGENT_STATUS[agent.status] || AGENT_STATUS.completed;
    return h("button", {
      class: "agent-tab", type: "button", role: "tab", id: `agent-tab-${agent.ref}`, dataset: { ref: agent.ref },
      "aria-selected": selected ? "true" : "false", "aria-controls": "agent-stage", tabIndex: selected ? 0 : -1,
      title: [agentName(agent), agent.role, word].filter(Boolean).join(" · "),
      on: { click: () => choose(agent.ref) },
    }, h("span", { class: `dot tone-${tone}` }), h("span", { class: "agent-tab-name", text: agentName(agent) }),
      h("span", { class: "visually-hidden", text: word }));
  }

  function choose(ref) {
    chosen = ref;
    render();
  }

  function render() {
    const session = store.selected();
    const list = agents();
    const visible = store.state.ui.agents && list.length > 0;
    root.hidden = !visible;
    if (!visible) {
      stop();
      if (store.state.ui.agents) store.setUi("agents", false);
      return;
    }
    const agent = list.find((entry) => entry.ref === chosen) || list[0];
    chosen = agent.ref;
    const signature = JSON.stringify(list.map((entry) => [entry.ref, entry.name, entry.role, entry.status, entry.ref === chosen]));
    if (tabs.dataset.signature !== signature) {
      const focused = tabs.contains(document.activeElement);
      tabs.dataset.signature = signature;
      tabs.replaceChildren(...list.map((entry) => tab(entry, entry.ref === chosen)));
      const current = tabs.querySelector('[aria-selected="true"]');
      if (focused) current.focus();
      current.scrollIntoView({ block: "nearest", inline: "nearest" });
    }
    stage.setAttribute("aria-labelledby", `agent-tab-${agent.ref}`);
    const parent = (session.agents || []).find((entry) => entry.ref === agent.parent);
    const task = [parent ? t("由「{name}」派出", { name: agentName(parent) }) : "", agent.role, agent.task].filter(Boolean).join("\n");
    about.hidden = !task;
    about.lastElementChild.textContent = task;
    if (shown !== `${session.key}\n${agent.ref}`) {
      about.open = false;
      open(session, agent);
    } else view.show(session, agent);
  }

  tabs.addEventListener("keydown", (event) => {
    const all = [...tabs.children];
    const at = all.findIndex((node) => node.dataset.ref === chosen);
    const next = { ArrowLeft: at - 1, ArrowRight: at + 1, Home: 0, End: all.length - 1 }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    choose(all[(next + all.length) % all.length].dataset.ref);
  });

  // Width -------------------------------------------------------------

  function room() {
    return window.innerWidth - document.getElementById("sidebar").offsetWidth;
  }

  function setWidth(value, remember) {
    const most = Math.max(MIN_WIDTH, room() - MIN_MAIN);
    const width = value ? Math.round(Math.min(most, Math.max(MIN_WIDTH, value))) : 0;
    if (width) app.style.setProperty("--agents-w", `${width}px`);
    else app.style.removeProperty("--agents-w");
    grip.setAttribute("aria-valuemin", String(MIN_WIDTH));
    grip.setAttribute("aria-valuemax", String(most));
    grip.setAttribute("aria-valuenow", String(width || Math.round(room() / 2)));
    if (remember) storageSet(WIDTH_KEY, String(width));
  }

  grip.addEventListener("pointerdown", (event) => {
    if (event.button) return;
    event.preventDefault();
    grip.setPointerCapture(event.pointerId);
    const move = (moved) => setWidth(window.innerWidth - moved.clientX, false);
    const done = () => {
      grip.removeEventListener("pointermove", move);
      setWidth(root.offsetWidth, true);
    };
    grip.addEventListener("pointermove", move);
    grip.addEventListener("lostpointercapture", done, { once: true });
  });
  grip.addEventListener("dblclick", () => setWidth(0, true));
  grip.addEventListener("keydown", (event) => {
    const step = { ArrowLeft: STEP, ArrowRight: -STEP }[event.key];
    if (step) setWidth(root.offsetWidth + step, true);
    else if (event.key === "Home") setWidth(0, true);
    else return;
    event.preventDefault();
  });
  const saved = () => setWidth(Number(storageGet(WIDTH_KEY)) || 0, false);
  window.addEventListener("resize", saved);
  saved();

  store.on("ui", () => {
    if (store.state.ui.agents && root.hidden) opener = document.activeElement;
    render();
  });
  for (const topic of ["snapshot", "sessions", "selection"]) store.on(topic, render);
  render();
}
