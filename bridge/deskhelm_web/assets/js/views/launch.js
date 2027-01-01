// Directory names are for display. Only the current listener's IDs go back.
import { agentLogo } from "../logos.js";
import { launchCatalog, launchSession } from "../api.js";
import { h, icon, newId } from "../dom.js";
import { t } from "../i18n.js";

const errors = {
  unauthorized: t("登录已失效，请重新打开电脑上的 Web 链接。"),
  launch_epoch_changed: t("电脑的目录或连接已更新，请重新选择工作目录。"),
  launch_not_allowed: t("工作目录或 Agent 已不可用，请重新选择。"),
  launch_directory_changed: t("无法读取这个目录，请检查电脑上的目录和权限。"),
  launch_directory_limit: t("目录过深或项目过多，请在电脑上指定更小的根目录。"),
  launch_busy: t("此目录已有该 Agent 的启动窗口，或电脑正忙。请先检查会话列表。"),
  launch_failed: t("启动失败，请在电脑上检查工作目录和 Kitty。"),
  bridge_unavailable: t("电脑尚未连上 Bridge，请稍后重试。"),
};
const unknown = t("无法确认是否已创建，请先查看会话列表和电脑上的终端。");

export function mountLaunch(store, trigger, actions) {
  const dialog = h("dialog", { class: "launch", "aria-labelledby": "launch-title" });
  const close = h("button", { class: "icon-button", "aria-label": t("关闭"), on: { click: () => dialog.close() } }, icon("close"));
  const location = h("strong", { class: "launch-path" });
  const up = h("button", { class: "button ghost", text: t("上一级"), on: { click: () => load(trail.slice(0, -1)) } });
  const folders = h("div", { class: "launch-folders", role: "group", "aria-label": t("目录列表") });
  const pages = h("div", { class: "launch-pages" });
  const vendors = h("div", { class: "launch-vendors", role: "radiogroup", "aria-label": "Agent" });
  const standard = h("input", { type: "radio", name: "access", value: "default", checked: true });
  const full = h("input", { type: "radio", name: "access", value: "full" });
  const description = h("small");
  const permission = h("div", { class: "launch-section", role: "radiogroup", "aria-label": t("访问权限") },
    h("div", { class: "launch-caption", text: t("访问权限") }),
    h("div", { class: "launch-modes" },
      h("label", {}, standard, h("span", {}, t("默认审批"), description)),
      h("label", {}, full, h("span", {}, t("完全访问"), h("small", { text: t("跳过操作审批") })))));
  let agent = "";
  const fields = h("fieldset", {},
    h("div", { class: "launch-row" }, h("span", { class: "launch-caption", text: t("工作目录") }), up),
    location, folders, pages,
    h("div", { class: "launch-section" }, h("div", { class: "launch-caption", text: "Agent" }), vendors), permission);
  const message = h("p", { class: "launch-notice", role: "status" });
  const retry = h("button", { class: "button", text: t("重新读取"), on: { click: () => load([]) } });
  const create = h("button", { class: "button primary", text: t("创建会话"), on: { click: submit } });
  dialog.append(
    h("div", { class: "launch-row" }, h("h2", { id: "launch-title", text: t("新建会话") }), close),
    fields, h("div", { class: "launch-actions" }, message, retry, create));
  document.body.append(dialog);

  let trail = [];
  let catalog = null;
  let generation = 0;
  let loading = false;
  let pending = false;
  let expected = null;
  let notice = "";
  let timer;

  function render() {
    const online = store.state.connected && store.state.stream === "open";
    if (expected && online) {
      const session = store.state.sessions.get(expected.key);
      if (expected.epoch !== store.state.epoch) {
        finish(t("连接已更新，请在会话列表中查看新会话。"));
        return;
      }
      if (store.canControl(session) && session.activity !== "starting") {
        if (dialog.open) {
          store.select(session.key);
          store.setUi("drawer", false);
          dialog.close();
        }
        finish(t("会话已创建。"));
        return;
      }
    }
    if (!dialog.open) return;
    const active = catalog?.enabled && (trail.length || catalog.projects.length);
    permission.hidden = !["codex", "claude"].includes(agent);
    description.textContent = agent === "claude" ? t("按 Claude 规则询问") : t("只读沙箱，按需询问");
    full.disabled = catalog?.[`${agent}_full_access`] !== true;
    fields.hidden = !active;
    fields.disabled = loading || pending || !online;
    create.hidden = !active;
    create.disabled = fields.disabled || !trail.length || !agent || Boolean(notice);
    create.textContent = pending ? t("正在创建…") : t("创建会话");
    retry.hidden = !online || loading || pending || !notice;
    message.classList.toggle("warning", !notice && !pending && !loading && full.checked);
    message.textContent = !online ? t("等待电脑连接并同步…") : loading ? t("正在读取工作目录…")
      : expected ? t("会话已创建，正在同步会话列表…") : pending ? t("等待 Agent 就绪。如需登录或确认，请查看电脑上的终端。")
      : notice || (!permission.hidden && full.disabled
        ? t("当前工作站未提供完全访问，请更新电脑端。")
        : !permission.hidden && full.checked
          ? t("可免审批执行命令、联网并修改目录外文件。")
          : t("在本机 Kitty 终端中打开"));
  }

  function showChoices() {
    const current = trail.at(-1);
    up.hidden = !current;
    location.hidden = !current;
    location.textContent = trail.map((entry) => entry.label).join(" / ");
    const choices = catalog.projects.map((item) => {
      const enter = () => {
        const next = [...trail, { ...item, page: 0 }];
        if (item.browse) load(next);
        else {
          notice = "";
          trail = next;
          catalog = { ...catalog, projects: [], more: false };
          showChoices();
          render();
        }
      };
      return h("button", { class: "launch-folder", on: { click: enter } },
        icon("folder"), h("span", { text: item.label }), item.browse ? icon("chevron") : null);
    });
    if (!choices.length && current?.browse) choices.push(h("p", { text: t("没有子目录，可在当前目录创建会话。") }));
    folders.hidden = !choices.length;
    folders.replaceChildren(...choices);
    folders.scrollTop = 0;
    pages.replaceChildren();
    pages.hidden = !(current?.page || catalog.more);
    if (!pages.hidden) {
      for (const step of [-1, 1]) {
        const turn = () => load([...trail.slice(0, -1), { ...current, page: current.page + step }]);
        pages.append(h("button", { class: "button ghost", text: step < 0 ? t("上一页") : t("下一页"),
          disabled: step < 0 ? !current.page : !catalog.more, on: { click: turn } }));
      }
    }
    standard.checked = true;
    if (!catalog.vendors.some((v) => v.id === agent)) agent = "";
    vendors.replaceChildren(...catalog.vendors.map((v) => h("label", {},
      h("input", { type: "radio", name: "agent", value: v.id, checked: agent === v.id }),
      agentLogo(v.id, v.label), h("span", { text: v.label }))));
  }

  async function load(next) {
    const request = ++generation;
    const current = next.at(-1);
    const epoch = catalog?.epoch;
    loading = true;
    notice = "";
    render();
    const result = await launchCatalog(epoch, current?.id, current?.page);
    if (!dialog.open || generation !== request) return;
    loading = false;
    if (result.error || !Array.isArray(result.projects) || !Array.isArray(result.vendors)
        || (current && (result.directory !== current.id || result.epoch !== epoch || result.page !== current.page))) {
      notice = errors[result.error] || t("读取目录失败，请检查连接后重试。");
      if (result.error === "launch_epoch_changed") catalog = null;
    } else {
      catalog = result;
      trail = next;
      if (!next.length && !catalog.projects.length) {
        notice = t("请在电脑运行 deskhelm，输入 7 授权工作目录，再点“重新读取”。");
      } else if (!catalog.enabled) {
        notice = t("请确认电脑已安装 Kitty 和至少一个受支持的 Agent。");
      }
      showChoices();
    }
    render();
  }

  function finish(text) {
    clearTimeout(timer);
    expected = null;
    pending = false;
    notice = text;
    if (!dialog.open) actions.announce(text);
    render();
  }

  async function submit() {
    if (!dialog.open || pending || loading || create.disabled || !catalog?.enabled || !trail.length || !agent) return;
    const epoch = store.state.epoch;
    const project = trail.length > 1 ? trail.at(-1).label : trail.at(-1).id;
    const command = { epoch: catalog.epoch, command_id: newId(), project_id: trail.at(-1).id, agent_id: agent };
    if (full.checked) {
      const name = agent === "claude" ? "Claude" : "Codex";
      if (permission.hidden || full.disabled || !window.confirm(
        t("为 {place} 启动完全访问的 {name}？\n可免审批执行命令、联网并修改工作目录外的文件。断开远程连接不会恢复审批。", { place: location.textContent, name }))) return;
      command.access = "full";
      standard.checked = true;
    }
    pending = true;
    render();
    const result = await launchSession(command);
    const session = result.session;
    if (result.status === "opened" && session?.project_id === project && session.agent_id === command.agent_id
        && typeof session.session_id === "string" && session.session_id) {
      expected = { epoch, key: [session.agent_id, session.session_id, session.project_id].join("\u001f") };
      timer = setTimeout(() => finish(t("会话已启动，尚未出现在列表中。请在电脑上查看。")), 30000);
      render();
    } else {
      if (result.error === "launch_epoch_changed") catalog = null;
      finish(errors[result.error || result.code] || unknown);
    }
  }

  permission.addEventListener("change", render);
  vendors.addEventListener("change", (event) => {
    agent = event.target.value;
    standard.checked = true;
    if (notice === errors.launch_busy) notice = "";
    render();
  });
  trigger.addEventListener("click", () => {
    dialog.showModal();
    if (pending) return render();
    catalog = null;
    trail = [];
    agent = "";
    vendors.replaceChildren();
    load([]);
  });
  for (const topic of ["connection", "snapshot", "sessions"]) store.on(topic, render);
}
