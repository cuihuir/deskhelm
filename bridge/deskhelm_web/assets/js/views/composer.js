// The composer: prompt text and an optional file, send and stop, and the model menu for
// sessions that can change their model for the next turn. A prompt sent while a turn
// runs waits for it in the Bridge's queue, or joins it with "send now" (ADR 0059).

import { control, sessionFields } from "../api.js";
import { h, icon, newId } from "../dom.js";
import { agentCount, EFFORT_TEXT, UNKNOWN_OUTCOMES, actionOf, presenceOnly, resultText } from "../text.js";
import { t } from "../i18n.js";

const MAX_ATTACHMENT_BYTES = 8 * 1024 * 1024;
const MAX_ATTACHMENT_DRAFTS = 4;

// Text drafts cross the reload that changes the language, once.
const DRAFTS_KEY = "deskhelm-web-drafts";

export function handOverDrafts(drafts) {
  if (drafts.length) window.sessionStorage.setItem(DRAFTS_KEY, JSON.stringify(drafts));
}

function takeDrafts() {
  try {
    const kept = JSON.parse(window.sessionStorage.getItem(DRAFTS_KEY) || "[]");
    window.sessionStorage.removeItem(DRAFTS_KEY);
    return kept;
  } catch (error) {
    return [];
  }
}

export function mountComposer(store, root, actions) {
  const drafts = new Map(takeDrafts());
  const attachments = new Map();
  let attachmentEpoch = store.state.epoch;
  let picker = null;
  let upload = null;
  let draftKey = null;
  const prompt = h("textarea", { id: "prompt", rows: "1", autocomplete: "off", spellcheck: "false", enterkeyhint: "send", "aria-label": t("给会话的指令") });
  const send = h("button", { class: "send", type: "submit", title: t("发送（Enter）"), "aria-label": t("发送") }, icon("send"));
  const sendNow = h("button", { class: "send-now", type: "button", title: t("立即发送（Ctrl+Enter）：加入正在进行的这一轮"),
    text: t("立即发送"), on: { click: () => submit(true) } });
  const stop = h("button", { class: "stop", type: "button", title: t("中断这一轮"), "aria-label": t("中断这一轮"), on: { click: actions.interrupt } }, icon("stop"));
  let fileInput = h("input", { id: "prompt-file", type: "file", hidden: true });
  const attach = h("button", { class: "icon-button composer-attach", type: "button", title: t("添加附件（最多 8 MiB）"),
    "aria-label": t("添加附件") }, icon("attachment"));
  const attachmentName = h("span", { class: "attachment-name", dir: "auto" });
  const remove = h("button", { class: "icon-button", type: "button", "aria-label": t("移除附件"), title: t("移除附件") }, icon("close"));
  const attachmentChip = h("div", { class: "attachment-chip", hidden: true }, icon("file"), attachmentName, remove);
  const attachmentStatus = h("div", { class: "attachment-status", role: "status" });
  const access = h("select", { id: "session-access", "aria-label": t("当前会话访问权限"), hidden: true },
    new Option(t("只读"), "read-only"), new Option(t("工作区写入"), "workspace"), new Option(t("完全访问"), "full"),
    new Option(t("等待确认"), "pending"), new Option(t("权限未知"), "unknown"), new Option(t("默认审批"), "default"));
  const chipLabel = h("span", { class: "chip-label" });
  const chip = h("button", { class: "chip", type: "button", "aria-haspopup": "dialog", "aria-expanded": "false" }, chipLabel, icon("chevron"));
  const menu = h("div", { class: "menu", role: "dialog", "aria-label": t("下一轮的模型与推理"), hidden: true });
  const unknown = h("div", { class: "composer-notice", hidden: true },
    h("span", { text: t("操作结果未知，请查看 Agent") }),
    h("button", { class: "icon-button", type: "button", "aria-label": t("关闭操作提示"),
      on: { click: () => store.setUnknown(store.state.selected, false) } }, icon("close")));
  const agentsLabel = h("span");
  const agents = h("button", { class: "agents-chip", type: "button", "aria-controls": "agents", "aria-expanded": "false", hidden: true,
    on: { click: () => store.setUi("agents") } }, h("span", { class: "dot" }), agentsLabel);
  const statusLine = h("p", { class: "status-line", dir: "auto", hidden: true });
  const hint = h("p", { class: "composer-hint" });
  root.replaceChildren(
    agents,
    unknown,
    h(
      "div",
      { class: "composer-box" },
      prompt,
      fileInput,
      attachmentChip,
      attachmentStatus,
      h("div", { class: "composer-row" }, h("div", { class: "composer-left" }, attach, chip,
        h("div", { class: "access-control" }, icon("shield"), access, icon("chevron"))), h("div", { class: "composer-right" }, sendNow, stop, send)),
      menu,
    ),
    statusLine,
    hint,
  );

  root.addEventListener("submit", (event) => {
    event.preventDefault();
    submit();
  });
  prompt.addEventListener("keydown", (event) => {
    // keyCode 229 is a key that an input method is still composing.
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
      event.preventDefault();
      submit(event.ctrlKey || event.metaKey);
    }
  });
  prompt.addEventListener("input", () => {
    saveDraft(draftKey, prompt.value);
    resize();
    sync();
  });
  const canAttach = (session) => session?.max_attachment_bytes > 0;
  attach.addEventListener("click", () => {
    const { session, ready } = state();
    if (!ready || !canAttach(session) || upload) return;
    const input = fileInput.cloneNode();
    fileInput.replaceWith(input);
    fileInput = input;
    const selection = { key: session.key };
    picker = selection;
    input.addEventListener("cancel", () => {
      if (picker === selection) picker = null;
    }, { once: true });
    input.addEventListener("change", () => selectAttachment(input, selection), { once: true });
    input.click();
  });

  function selectAttachment(input, selection) {
    const file = input.files[0];
    input.value = "";
    if (picker !== selection) return;
    picker = null;
    const { session, ready } = state();
    const { key } = selection;
    if (!file || !ready || key !== session.key || !canAttach(session) || upload) return;
    if (file.size > MAX_ATTACHMENT_BYTES) {
      attachmentStatus.textContent = t("附件不能超过 8 MiB。请选择较小的文件。");
    } else if (!attachments.has(key) && attachments.size >= MAX_ATTACHMENT_DRAFTS) {
      attachmentStatus.textContent = t("附件草稿已满。请先发送或移除其他会话的附件。");
    } else {
      attachments.set(key, file);
      attachmentStatus.textContent = "";
      sync();
    }
  }
  remove.addEventListener("click", () => {
    if (upload?.key === draftKey) return;
    attachments.delete(draftKey);
    attachmentStatus.textContent = "";
    sync();
    if (!attach.disabled && !attach.hidden) attach.focus();
  });
  chip.addEventListener("click", (event) => {
    event.stopPropagation();
    store.setUi("menu");
  });
  menu.addEventListener("click", (event) => event.stopPropagation());
  document.addEventListener("click", () => store.setUi("menu", false));

  function resize() {
    prompt.style.height = "auto";
    prompt.style.height = `${prompt.scrollHeight}px`;
  }

  // The same draft wraps differently when the transcript gets narrower.
  let width = 0;
  new ResizeObserver(([entry]) => {
    if (entry.contentRect.width === width) return;
    width = entry.contentRect.width;
    resize();
  }).observe(prompt);

  function saveDraft(key, text) {
    if (!store.retainsSession(key)) return;
    if (text) drafts.set(key, text);
    else drafts.delete(key);
  }

  function insert(text) {
    const spacer = prompt.value && !/\s$/.test(prompt.value) ? " " : "";
    prompt.value += spacer + text;
    saveDraft(draftKey, prompt.value);
    resize();
    sync();
    if (!prompt.disabled) prompt.focus();
  }

  // Give a prompt back to its session's draft, after whatever is typed there.
  function restore(key, text) {
    const draft = key === draftKey ? prompt.value : drafts.get(key) || "";
    const next = draft ? `${draft}${draft.endsWith("\n") ? "" : "\n"}${text}` : text;
    saveDraft(key, next);
    if (key !== draftKey) return;
    prompt.value = next;
    resize();
    sync();
    if (!prompt.disabled) prompt.focus();
  }

  function state() {
    const session = store.selected();
    const ready = store.canControl(session);
    // The workstation says whether a prompt waits and whether a running turn can take it.
    const submit = actionOf(session, "submit_prompt");
    const queues = ready && submit.queues === true;
    const steerable = ready && submit.steer === true;
    return { session, ready, queues, steerable };
  }

  async function submit(now = false) {
    const { session, ready, steerable } = state();
    const steer = now && steerable ? { steer: true } : {};
    const text = prompt.value;
    if (ready && attachments.has(session.key)) {
      if (canAttach(session) && !upload) await submitWithAttachment(session, text, attachments.get(session.key), steer);
      return;
    }
    if (!ready || !text.trim()) return;
    const commandId = newId();
    store.addPending(session.key, { commandId, text, status: "sending" });
    prompt.value = "";
    saveDraft(session.key, "");
    resize();
    sync();
    const result = await control({ kind: "submit_prompt", ...sessionFields(session), command_id: commandId, text, ...steer });
    const code = result.payload.code || result.payload.error;
    if (result.ok && (code === "dispatched" || code === "queued")) {
      store.updatePending(session.key, commandId, { status: code === "queued" ? "queued" : "sent" });
    } else if (UNKNOWN_OUTCOMES.has(code)) {
      store.updatePending(session.key, commandId, { status: "unknown" });
    } else {
      store.updatePending(session.key, commandId, { status: "failed", reason: resultText(result.payload, result.ok) });
      // Nothing reached the agent, so give the text back.
      if (!drafts.has(session.key)) {
        saveDraft(session.key, text);
        if (draftKey === session.key) {
          prompt.value = text;
          resize();
          sync();
        }
      }
    }
    actions.announce(resultText(result.payload, result.ok));
  }

  async function submitWithAttachment(session, text, file, steer) {
    const reader = new FileReader();
    const operation = { key: session.key, reader, epoch: store.state.epoch };
    upload = operation;
    attachmentStatus.textContent = t("正在读取附件…");
    sync();
    let data;
    try {
      data = await new Promise((resolve, reject) => {
        reader.onload = () => resolve(reader.result.split(",", 2)[1]);
        reader.onerror = reader.onabort = reject;
        reader.readAsDataURL(file.slice());
      });
    } catch (error) {
      if (upload === operation && draftKey === operation.key) {
        attachmentStatus.textContent = t("无法读取附件。请重新选择文件。");
      }
      if (upload === operation) upload = null;
      sync();
      return;
    }
    const current = state();
    if (upload !== operation || !current.ready || current.session.key !== operation.key
        || !canAttach(current.session) || operation.epoch !== store.state.epoch) {
      if (upload === operation) {
        upload = null;
        attachmentStatus.textContent = t("当前无法发送附件。请在会话可用后重试。");
      }
      sync();
      return;
    }
    operation.reader = null;
    attachmentStatus.textContent = t("正在发送附件…");
    const commandId = newId();
    store.addPending(session.key, { commandId, text: text || file.name, status: "sending" });
    const result = await control({
      kind: "submit_prompt", ...sessionFields(session), command_id: commandId, text, ...steer,
      attachment: { name: file.name, data },
    });
    const code = result.payload.code || result.payload.error;
    const accepted = result.ok && (code === "dispatched" || code === "queued");
    const unclear = UNKNOWN_OUTCOMES.has(code);
    store.updatePending(session.key, commandId, accepted ? { status: code === "queued" ? "queued" : "sent" } : unclear
      ? { status: "unknown" } : { status: "failed", reason: resultText(result.payload, result.ok) });
    if ((accepted || unclear) && attachments.get(session.key) === file) {
      attachments.delete(session.key);
      if ((drafts.get(session.key) || "") === text) {
        saveDraft(session.key, "");
        if (draftKey === session.key) {
          prompt.value = "";
          resize();
        }
      }
    }
    if (upload === operation) upload = null;
    if (draftKey === session.key) attachmentStatus.textContent = "";
    sync();
    actions.announce(resultText(result.payload, result.ok));
  }

  function sync() {
    const { session, ready, queues, steerable } = state();
    root.hidden = !session || presenceOnly(session);
    const key = session ? session.key : null;
    if (attachmentEpoch !== store.state.epoch) {
      attachmentEpoch = store.state.epoch;
      attachments.clear();
      picker = null;
      attachmentStatus.textContent = "";
    }
    if (!ready || key !== draftKey || !canAttach(session)) picker = null;
    if (upload?.reader && (upload.epoch !== attachmentEpoch || !ready || key !== upload.key || !canAttach(session))) {
      const reader = upload.reader;
      upload = null;
      reader.abort();
      attachmentStatus.textContent = "";
    }
    if (key !== draftKey) {
      prompt.blur();
      draftKey = key;
      attachmentStatus.textContent = "";
      prompt.value = drafts.get(key) || "";
      resize();
    }
    unknown.hidden = !store.state.unknown.has(key);
    // The output of the terminal's own status line command, as the host ran it.
    const count = agentCount(session);
    agents.hidden = !count;
    agentsLabel.textContent = count;
    agents.classList.toggle("is-running", (session?.agents || []).some((agent) => agent.status === "running"));
    agents.setAttribute("aria-expanded", store.state.ui.agents ? "true" : "false");
    const status = session?.status_line || "";
    statusLine.hidden = !status;
    if (statusLine.textContent !== status) statusLine.textContent = status;
    prompt.disabled = !ready;
    if (!session) prompt.placeholder = t("先选择一个会话");
    else if (session.lifecycle !== "active") prompt.placeholder = t("正在重连，暂时无法发送");
    else if (!ready) prompt.placeholder = t("正在连接…");
    else if (queues && session.activity === "starting") prompt.placeholder = t("{name} 正在启动，消息会先排队", { name: session.label });
    else if (queues) prompt.placeholder = t("{name} 正在工作，消息会排队到这一轮结束", { name: session.label });
    else prompt.placeholder = t("给 {name} 发送指令", { name: session.label });
    const file = attachments.get(key);
    attach.hidden = !canAttach(session);
    attach.disabled = !ready || Boolean(upload);
    attachmentChip.hidden = !file;
    attachmentName.textContent = file?.name || "";
    attachmentName.title = file?.name || "";
    remove.disabled = upload?.key === key;
    const empty = file ? !canAttach(session) || Boolean(upload) : !prompt.value.trim();
    send.disabled = !ready || upload?.key === key || empty;
    send.title = queues ? t("排队（Enter）：可以开始新一轮时发送") : t("发送（Enter）");
    send.setAttribute("aria-label", queues ? t("排队发送") : t("发送"));
    sendNow.hidden = !steerable;
    sendNow.disabled = upload?.key === key || empty;
    if (steerable) hint.textContent = t("Enter 排队，Ctrl+Enter 立即发送，Shift+Enter 换行。");
    else if (queues) hint.textContent = t("Enter 排队，Shift+Enter 换行。");
    else hint.textContent = t("Enter 发送，Shift+Enter 换行。");
    stop.hidden = !(ready && actionOf(session, "interrupt").state === "available");
    const settings = actionOf(session, "configure_session");
    const configurable = Boolean(settings.fields?.includes("model"));
    const claude = session?.agent_id === "claude";
    const modes = claude ? ["default", "full"] : ["workspace", "read-only", "full"];
    for (const option of access.options) option.hidden = !modes.includes(option.value);
    const entry = session && store.state.catalogs.get(session.key);
    const mode = entry?.data?.access;
    access.hidden = !mode || !settings.fields?.includes("access") || entry.rev !== session.catalog_rev;
    access.disabled = !ready || !settings.access_enabled || entry?.applying || !modes.includes(mode);
    access.title = settings.access_enabled ? t("当前会话访问权限 · 从下一轮起生效") : t("空闲后可切换访问权限");
    access.value = mode || "unknown";
    access.onchange = () => {
      const next = access.value;
      access.value = mode;
      if (access.disabled || mode === next || !modes.includes(next)) return;
      if (next === "full" && !window.confirm(t("为当前会话开启完全访问？\n从下一轮起，{name} 可免审批执行命令、联网并修改工作目录外的文件。", { name: claude ? "Claude" : "Codex" }))) return;
      actions.changeAccess(session, entry, next);
    };
    chip.hidden = !configurable;
    chip.disabled = !ready;
    if (settings.fields?.length && ready) actions.ensureCatalog(session);
    if (configurable) chipLabel.textContent = choiceLabel(store.state.catalogs.get(session.key));
    menu.hidden = !(configurable && ready && store.state.ui.menu);
    chip.setAttribute("aria-expanded", menu.hidden ? "false" : "true");
    if (!menu.hidden) paintMenu(session);
  }

  // Model menu --------------------------------------------------------

  function choiceLabel(entry) {
    const data = entry && entry.status === "ready" ? entry.data : null;
    if (!data || !data.model) return t("模型");
    const model = (data.models || []).find((item) => item && item.id === data.model);
    const name = model ? model.name || model.id : data.model;
    return data.reasoning_effort ? `${name} · ${EFFORT_TEXT[data.reasoning_effort] || data.reasoning_effort}` : name;
  }

  function paintMenu(session) {
    const epoch = store.state.epoch;
    const entry = store.state.catalogs.get(session.key);
    const content = [h("div", { class: "menu-title", text: t("从下一轮起使用") })];
    if (!entry && !session.catalog_rev) {
      content.push(h("p", { class: "hint", text: t("这个会话还没有提供模型列表。") }));
    } else if (!entry || entry.status === "loading") {
      content.push(h("p", { class: "hint", text: t("正在读取模型…") }));
    } else if (entry.status !== "ready" || !entry.data.available) {
      content.push(h("p", { class: "hint", text: t("这个会话暂时列不出模型。") }));
    } else {
      const data = entry.data;
      const models = (data.models || []).filter((item) => item && typeof item.id === "string");
      const current = models.find((item) => item.id === data.model);
      content.push(
        h("div", { class: "menu-label", text: t("模型") }),
        h("div", { class: "options", role: "radiogroup", "aria-label": t("模型") }, models.map((model) => h(
          "button",
          {
            class: "option", type: "button", role: "radio", "aria-checked": model.id === data.model ? "true" : "false",
            disabled: entry.applying, on: { click: () => choose(session, epoch, model, data) },
          },
          h("span", { text: model.name || model.id }),
          model.is_default ? h("span", { class: "option-note", text: t("默认") }) : null,
        ))),
      );
      const efforts = current && Array.isArray(current.efforts) ? current.efforts.filter((item) => item && typeof item.id === "string") : [];
      if (efforts.length) {
        content.push(
          h("div", { class: "menu-label", text: t("推理强度") }),
          h("div", { class: "segmented", role: "radiogroup", "aria-label": t("推理强度") }, efforts.map((effort) => h("button", {
            type: "button", role: "radio", "aria-checked": effort.id === data.reasoning_effort ? "true" : "false",
            title: effort.description || "", disabled: entry.applying,
            text: EFFORT_TEXT[effort.id] || effort.id,
            on: { click: () => actions.configure(session, epoch, current.id, effort.id) },
          }))),
        );
      }
      if (!models.length) {
        const unavailable = data.models_notice === "unavailable";
        content.push(h("p", { class: "hint", text: unavailable ? t("模型列表暂时取不到，稍后再打开。") : t("没有可切换的模型。") }));
      } else {
        content.push(h("button", {
          class: "link-button reset-choice", type: "button", disabled: entry.applying,
          text: t("恢复 Agent 自己的设置"), on: { click: () => actions.configure(session, epoch, null, null) },
        }));
      }
    }
    // A host either keeps the choice for its own turns or hands it to the
    // agent's native setting; the catalog says which.
    const native = entry && entry.status === "ready" && entry.data.settings_scope === "vendor_default";
    content.push(h("p", { class: "menu-note", text: native
      ? t("与终端里的 /model、/effort 相同：作用于整个会话，并由 Agent 保存为新会话的默认设置。只能在空闲时切换，换模型后下一次回复会重新读取整段对话。")
      : t("用于之后从这里和语音发出的指令，不改 Agent 的全局配置。") }));
    menu.replaceChildren(...content);
  }

  function choose(session, epoch, model, data) {
    const ids = Array.isArray(model.efforts) ? model.efforts.map((item) => item && item.id) : [];
    let effort = "";
    if (data.reasoning_effort && ids.includes(data.reasoning_effort)) effort = data.reasoning_effort;
    else if (model.default_effort && ids.includes(model.default_effort)) effort = model.default_effort;
    actions.configure(session, epoch, model.id, effort);
  }

  for (const topic of ["snapshot", "sessions"]) store.on(topic, () => {
    for (const key of drafts.keys()) if (!store.retainsSession(key)) drafts.delete(key);
    for (const key of attachments.keys()) if (!store.retainsSession(key)) attachments.delete(key);
    sync();
  });
  for (const topic of ["selection", "connection", "ui", "catalog", "unknown"]) store.on(topic, sync);
  store.on("selection", () => store.setUi("menu", false));
  sync();
  return {
    insert, restore, focus: () => prompt.focus(),
    drafts: () => [...drafts],
    hasAttachments: () => attachments.size > 0 || upload !== null,
  };
}
