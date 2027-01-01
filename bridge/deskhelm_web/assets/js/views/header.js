// The top bar of the selected session, and the banner for connection trouble.

import { h, icon } from "../dom.js";
import { NOTICE_TEXT, activityDetail, activityTone, presenceOnly } from "../text.js";
import { agentLogo } from "../logos.js";
import { t } from "../i18n.js";

export function runtimeLine(session) {
  const { name, version } = session.runtime;
  if (!version) return name;
  return name && !version.toLowerCase().includes(name.toLowerCase()) ? `${name} ${version}` : version;
}

export function mountHeader(store, root, banner, actions) {
  const badge = h("span", { class: "title-avatar" });
  const title = h("h1", { text: "DeskHelm" });
  const pill = h("span", { class: "pill", hidden: true });
  const subtitle = h("p", { class: "subtitle" });
  const focusLabel = h("span", { class: "label", text: t("语音聚焦") });
  const focus = h("button", { class: "button ghost", type: "button", on: { click: actions.focus } }, icon("mic"), focusLabel);
  const details = h(
    "button",
    { class: "icon-button", type: "button", title: t("会话详情"), "aria-label": t("会话详情"), on: { click: () => store.setUi("details") } },
    icon("info"),
  );
  root.replaceChildren(
    h("button", { class: "icon-button only-narrow", type: "button", "aria-label": t("会话列表"), on: { click: () => store.setUi("drawer", true) } }, icon("menu")),
    badge,
    h("div", { class: "title" }, h("div", { class: "title-line" }, title, pill), subtitle),
    h("div", { class: "actions" }, focus, details),
  );

  function render() {
    const session = store.selected();
    const { state } = store;
    const observed = presenceOnly(session);
    badge.hidden = !session;
    badge.replaceChildren(session ? agentLogo(session.agent_id, session.label) : "");
    title.textContent = session ? session.label : "DeskHelm";
    subtitle.textContent = session
      ? [session.project_id, runtimeLine(session), observed ? session.session_id.slice(-8) : ""].filter(Boolean).join(" · ")
      : t("本地 Agent 控制台");
    pill.hidden = !session;
    if (session) {
      pill.className = `pill tone-${activityTone(session)}`;
      pill.textContent = activityDetail(session);
      if (state.connected && state.stream === "open") pill.prepend(h("span", { class: "dot" }));
    }
    const focused = Boolean(session) && state.focus === session.key;
    focus.hidden = !session || observed;
    focus.disabled = focused || !store.canControl(session);
    focus.classList.toggle("is-on", focused);
    focusLabel.textContent = focused ? t("语音已聚焦") : t("语音聚焦");
    focus.setAttribute("aria-label", focusLabel.textContent);
    focus.title = focused ? t("按住右 Alt 说话会发给这个会话") : t("让按住右 Alt 说的话发给这个会话");
    details.hidden = !session;
    details.setAttribute("aria-expanded", state.ui.details ? "true" : "false");
    renderBanner();
  }

  // An informational notice stays dismissed for the Bridge instance it was about.
  let dismissed = "";
  let shown = "";

  function renderBanner() {
    const { state } = store;
    const notice = `${state.epoch}:${state.notice}`;
    let text = "";
    let tone = "warn";
    if (state.stream === "signed_out") [text, tone] = [t("登录已失效。请在电脑运行 deskhelm，打开总览中的 Web 登录链接。"), "danger"];
    else if (state.stream === "lost") text = t("与页面服务的连接已断开，正在重连…");
    else if (state.stream === "open" && !state.connected) text = NOTICE_TEXT.bridge_unavailable;
    else if (NOTICE_TEXT[state.notice] && notice !== dismissed) [text, tone] = [NOTICE_TEXT[state.notice], "info"];
    // The banner is a status region; redrawing the same words would repeat them.
    if (`${tone}:${text}` === shown) return;
    shown = `${tone}:${text}`;
    banner.hidden = !text;
    banner.className = `banner tone-${tone}`;
    const close = tone === "info"
      ? h("button", { class: "icon-button", type: "button", "aria-label": t("知道了"), on: { click: () => { dismissed = notice; renderBanner(); } } }, icon("close"))
      : null;
    banner.replaceChildren(icon(tone === "info" ? "info" : "alert"), h("span", { text }), close);
  }

  for (const topic of ["snapshot", "sessions", "selection", "ui", "connection"]) store.on(topic, render);
  render();
}
