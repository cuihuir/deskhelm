// Wires the store, the event stream, the views, and the page's actions.

import { catalog, control, openStream, sessionFields } from "./api.js";
import { newId } from "./dom.js";
import { createStore, storageGet, storageSet } from "./store.js";
import { UNKNOWN_OUTCOMES, actionOf, countdown, messageTime, relativeTime, resultText } from "./text.js";
import { mountAgents } from "./views/agents.js";
import { handOverDrafts, mountComposer } from "./views/composer.js";
import { mountDetails } from "./views/details.js";
import { mountHeader } from "./views/header.js";
import { mountLaunch } from "./views/launch.js";
import { mountSidebar } from "./views/sidebar.js";
import { mountTranscript } from "./views/transcript.js";
import { LANGUAGE_CHOICE, storeLanguage, t, translatePage } from "./i18n.js";

const THEME_KEY = "deskhelm-web-theme";
const SIDEBAR_KEY = "deskhelm-web-sidebar";
const systemLight = window.matchMedia("(prefers-color-scheme: light)");
const store = createStore();
const app = document.getElementById("app");
const live = document.getElementById("live");
let composer = null;

function announce(text) {
  live.textContent = "";
  requestAnimationFrame(() => {
    live.textContent = text;
  });
}

async function run(kind, session, extra) {
  const result = await control({ kind, ...sessionFields(session), command_id: newId(), ...extra });
  if (UNKNOWN_OUTCOMES.has(result.payload.code || result.payload.error)) store.setUnknown(session.key, true);
  announce(resultText(result.payload, result.ok));
  return result;
}

async function respond(kind, session, epoch, approvalId, answers) {
  if (epoch !== store.state.epoch || !store.canControl(session) || store.state.selected !== session.key
      || store.state.deciding.has(approvalId)) return;
  const ticket = store.selected().approvals.find((entry) => entry.approval_id === approvalId);
  const dismiss = kind === "dismiss_input";
  if (!ticket || ticket.expires_at <= Date.now() || (dismiss ? !ticket.dismissible : !ticket.answerable)
      || ticket.kind !== (dismiss || kind === "answer" ? "input" : "approval")) return;
  store.setDeciding(approvalId, true);
  await run(kind, session, { approval_id: approvalId, answers });
  if (epoch === store.state.epoch) store.setDeciding(approvalId, false);
}

const actions = {
  announce,
  async focus() {
    const session = store.selected();
    if (store.canControl(session)) await run("focus", session);
  },
  async interrupt() {
    const session = store.selected();
    if (store.canControl(session)) await run("interrupt", session);
  },
  respond,
  // A withdrawn prompt goes back to the composer, so it can be changed and sent again.
  async withdraw(session, item) {
    if (!store.canControl(session) || store.state.acting.has(item.command_id)) return;
    store.setActing(item.command_id, true);
    const result = await run("withdraw_prompt", session, { prompt_id: item.command_id });
    store.setActing(item.command_id, false);
    if (result.ok && result.payload.code === "withdrawn" && composer) composer.restore(session.key, item.text);
  },
  async steerQueued(session, item) {
    if (!store.canControl(session) || store.state.acting.has(item.command_id)) return;
    store.setActing(item.command_id, true);
    await run("steer_prompt", session, { prompt_id: item.command_id });
    store.setActing(item.command_id, false);
  },
  putBack(key, text) {
    if (composer) composer.restore(key, text);
  },
  async loadCatalog(session) {
    if (!store.canControl(session)) return;
    const rev = session.catalog_rev;
    const loading = { status: "loading", data: null, rev };
    store.setCatalog(session.key, loading);
    const result = await catalog(session);
    if (store.state.catalogs.get(session.key) === loading) {
      store.setCatalog(session.key, { status: result.ok ? "ready" : "failed", data: result.payload, rev });
    }
  },
  async changeAccess(session, entry, access) {
    if (store.selected()?.key !== session.key || !store.canControl(session) || entry.applying
        || store.state.catalogs.get(session.key) !== entry || store.selected().catalog_rev !== entry.rev
        || !actionOf(store.selected(), "configure_session").access_enabled) return;
    const applying = { ...entry, applying: true };
    store.setCatalog(session.key, applying);
    await run("configure_session", session, { access });
    if (store.state.catalogs.get(session.key) === applying) store.setCatalog(session.key, entry);
  },
  async configure(session, epoch, model, effort) {
    if (epoch !== store.state.epoch || !store.canControl(session) || store.state.selected !== session.key) return;
    const entry = store.state.catalogs.get(session.key);
    if (!entry || entry.status !== "ready" || entry.applying) return;
    const applying = { ...entry, applying: true };
    store.setCatalog(session.key, applying);
    // Name only the settings the session can change, so a model choice is
    // never refused for an effort the agent keeps elsewhere.
    const settable = actionOf(session, "configure_session").fields || [];
    const payload = settable.includes("effort") ? { model, effort: effort || null } : { model };
    const result = await run("configure_session", session, payload);
    if (store.state.catalogs.get(session.key) !== applying) return;
    const data = { ...entry.data };
    // A choice shows at once and the host's next catalog confirms it; a reset
    // waits for that catalog to name the agent's own model.
    if (result.ok && result.payload.code === "dispatched" && model) {
      data.model = model;
      if ("effort" in payload) data.reasoning_effort = effort;
    }
    store.setCatalog(session.key, { ...entry, status: "ready", data, applying: false });
  },
  // Read the session's catalog when the host has pushed one this page has not read.
  ensureCatalog(session) {
    const entry = store.state.catalogs.get(session.key);
    if (session.catalog_rev && (!entry || (entry.status !== "loading" && entry.rev !== session.catalog_rev))) {
      actions.loadCatalog(session);
    }
  },
  insertText(session, text) {
    if (composer && store.state.selected === session.key) composer.insert(text);
  },
  toggleSidebar() {
    const collapsed = !app.classList.contains("is-collapsed");
    storageSet(SIDEBAR_KEY, collapsed ? "collapsed" : "open");
    applySidebar(collapsed);
  },
};

function themeChoice() {
  const choice = storageGet(THEME_KEY);
  return choice === "light" || choice === "dark" ? choice : "system";
}

function applyTheme(choice) {
  document.documentElement.dataset.theme = choice === "system" ? (systemLight.matches ? "light" : "dark") : choice;
}

function applySidebar(collapsed) {
  app.classList.toggle("is-collapsed", collapsed);
  const button = document.getElementById("collapse-sidebar");
  button.setAttribute("aria-expanded", collapsed ? "false" : "true");
  button.setAttribute("aria-label", collapsed ? t("展开侧栏") : t("收起侧栏"));
  button.title = button.getAttribute("aria-label");
}

function syncLayout() {
  const { ui } = store.state;
  app.classList.toggle("show-details", ui.details && Boolean(store.selected()));
  app.classList.toggle("show-agents", ui.agents && Boolean(store.selected()));
  app.classList.toggle("show-drawer", ui.drawer);
  document.getElementById("scrim").hidden = !(ui.drawer || ui.details || ui.agents);
}

function changeLanguage(event) {
  const select = event.target;
  if (!composer.hasAttachments() || window.confirm(t("切换语言会移除尚未发送的附件，继续吗？"))) {
    try {
      handOverDrafts(composer.drafts());
      if (storeLanguage(select.value)) {
        window.location.reload();
        return;
      }
    } catch (error) {
      // Without storage the drafts would be lost, so the page stays as it is.
    }
  }
  select.value = LANGUAGE_CHOICE;
}

translatePage();
const language = document.getElementById("language");
language.value = LANGUAGE_CHOICE;
language.addEventListener("change", changeLanguage);
const theme = document.getElementById("theme");
theme.value = themeChoice();
theme.addEventListener("change", () => {
  storageSet(THEME_KEY, theme.value);
  applyTheme(theme.value);
});
systemLight.addEventListener("change", () => applyTheme(theme.value));
applyTheme(theme.value);
applySidebar(storageGet(SIDEBAR_KEY) === "collapsed");

mountSidebar(store, document.getElementById("sidebar"), actions);
mountLaunch(store, document.getElementById("new-session"), actions);
mountHeader(store, document.getElementById("topbar"), document.getElementById("banner"), actions);
mountTranscript(store, {
  scroller: document.getElementById("scroller"),
  root: document.getElementById("transcript"),
  jump: document.getElementById("jump"),
}, actions);
composer = mountComposer(store, document.getElementById("composer"), actions);
mountDetails(store, document.getElementById("details"), actions);
mountAgents(store, document.getElementById("agents"), actions);

for (const topic of ["ui", "selection", "snapshot"]) store.on(topic, syncLayout);

// The tab title counts the approvals waiting anywhere, for a page in the background.
function syncTitle() {
  let waiting = 0;
  for (const session of store.state.sessions.values()) {
    waiting += session.approvals.filter((ticket) => ticket.kind === "approval").length;
  }
  document.title = waiting ? `(${waiting}) DeskHelm` : "DeskHelm";
}
for (const topic of ["snapshot", "sessions"]) store.on(topic, syncTitle);
document.getElementById("scrim").addEventListener("click", () => {
  store.setUi("drawer", false);
  store.setUi("details", false);
  store.setUi("agents", false);
});
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape" || document.querySelector("dialog[open]")) return;
  for (const name of ["menu", "drawer", "details", "agents"]) {
    if (store.state.ui[name]) {
      store.setUi(name, false);
      return;
    }
  }
});

// Countdowns every second; relative times every half minute.
const transcriptRoot = document.getElementById("transcript");
const sessionList = document.getElementById("session-list");
let ticks = 0;
setInterval(() => {
  const now = Date.now();
  for (const node of transcriptRoot.querySelectorAll("[data-expires]")) {
    const expires = Number(node.dataset.expires);
    node.textContent = countdown(expires, now);
    const card = expires <= now && node.closest(".approval, .question-card");
    if (card) {
      // The Bridge refuses an expired decision or answer; do not offer one.
      card.classList.remove("is-live");
      for (const control of card.querySelectorAll("button, input")) control.disabled = true;
    }
  }
  ticks += 1;
  if (ticks % 30 === 0) {
    for (const node of sessionList.querySelectorAll("[data-time]")) node.textContent = relativeTime(Number(node.dataset.time), now);
    // After midnight a bare time needs its date.
    for (const node of document.querySelectorAll(".msg-time")) node.textContent = messageTime(Number(node.dataset.at), now);
  }
}, 1000);

syncLayout();
openStream(store);
