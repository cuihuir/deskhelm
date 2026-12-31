// The selected session's transcript. Each item is one keyed node; a patch
// replaces or extends only its own node, so expanded tools stay open and a
// streaming reply does not redraw the rest.

import { append, copyText, h, icon, nearBottom } from "../dom.js";
import { sessionImages } from "../image.js";
import { diffBlock, looksLikeDiff, markdownStream, renderMarkdown } from "../markdown.js";
import { LANGUAGE, LOCALE, t } from "../i18n.js";
import {
  actionOf, countdown, historyHint, messageTime, outcomeText, presenceOnly, queueText, resolutionText, toolIcon, toolStatusText, toolWord,
} from "../text.js";

const STREAM_RENDER_MS = 50;
const MAX_STREAM_RENDER_MS = 1000;
const BUSY = new Set(["working", "starting"]);
// A tool status's tone and icon; a running tool spins instead.
const TOOL_MARKS = {
  running: ["", ""],
  done: ["ok", "check"],
  failed: ["danger", "cross"],
  declined: ["muted", "cross"],
  stopped: ["muted", "stop"],
};

export function mountTranscript(store, { scroller, root, jump }, actions) {
  const list = h("div", { class: "items" });
  const tail = h("div", { class: "tail" });
  root.replaceChildren(list, tail);
  const images = sessionImages(follow);
  const nodes = new Map();
  const fallbackCards = new Map();
  const expanded = new Map();
  const positions = new Map();
  const dirty = new Set();
  // The element of a reply that is still arriving -> what draws its text.
  const streams = new WeakMap();
  // What the user chose or typed for a question lives outside its node, and a
  // question card is redrawn only when its state changes, so the agent's
  // other activity never takes a half-typed answer away.
  const drafts = new Map();
  const cardStates = new Map();
  // Session key -> ids of unsent queued prompts the user cleared from view.
  const dismissed = new Map();
  let key = null;
  let epoch = store.state.epoch;
  let timer = 0;

  jump.addEventListener("click", () => {
    scroller.scrollTo({ top: scroller.scrollHeight, behavior: "smooth" });
  });
  scroller.addEventListener("scroll", () => {
    if (nearBottom(scroller)) jump.hidden = true;
  });

  // Rendering ---------------------------------------------------------

  function renderAll() {
    if (epoch !== store.state.epoch) {
      epoch = store.state.epoch;
      positions.clear();
      expanded.clear();
      drafts.clear();
      dismissed.clear();
    } else if (store.state.sessions.has(key)) {
      positions.set(key, nearBottom(scroller) ? null : scroller.scrollTop);
    }
    images.reset(list);
    key = store.state.selected;
    fallbackCards.clear();
    nodes.clear();
    cardStates.clear();
    dirty.clear();
    const session = store.selected();
    if (!session) {
      list.replaceChildren(hero());
      tail.replaceChildren();
      jump.hidden = true;
      return;
    }
    list.replaceChildren();
    if (!presenceOnly(session)) {
      for (const item of store.items(key).values()) place(item);
    }
    renderTail();
    const position = positions.get(key);
    scroller.scrollTop = typeof position === "number" ? position : scroller.scrollHeight;
    jump.hidden = nearBottom(scroller);
  }

  function place(item) {
    const node = render(item);
    if (item.type === "approval" || item.type === "input") cardStates.set(item.id, cardStatus(item).signature);
    const old = nodes.get(item.id);
    if (old) {
      images.release(old);
      old.replaceWith(node);
    } else list.append(node);
    nodes.set(item.id, node);
  }

  function render(item) {
    try {
      if (item.type === "message") return message(item);
      if (item.type === "tool") return tool(item);
      if (item.type === "approval") return approval(item);
      if (item.type === "input") return input(item);
      if (item.type === "turn") return turn(item);
      // A queued prompt is drawn by the composer, in the tail, until it leaves the queue.
      return h("div", { hidden: true });
    } catch (error) {
      // One item that cannot be drawn must not take the transcript with it.
      console.error(error);
      return h("div", { class: "msg system" }, h("p", { text: t("这一项无法显示") }));
    }
  }

  function markdown(text, previews) {
    try {
      return renderMarkdown(text, previews);
    } catch (error) {
      console.error(error);
      return document.createTextNode(text);
    }
  }

  function drawStream(body, text) {
    try {
      streams.get(body).update(text);
    } catch (error) {
      console.error(error);
      body.textContent = text;
      streams.set(body, markdownStream(body));
    }
  }

  function previews(item) {
    return (item.images || []).map(image => images.preview(key, image));
  }

  // The Bridge's clock, so every surface shows the same time.
  function sentAt(item) {
    if (!item.at) return null;
    const date = new Date(item.at);
    return h("time", {
      class: "msg-time", datetime: date.toISOString(), title: date.toLocaleString(LOCALE, { hour12: false }),
      dataset: { at: item.at }, text: messageTime(item.at),
    });
  }

  function message(item) {
    if (item.role === "user") {
      return h("div", { class: "msg user" }, h("div", { class: "bubble", text: item.text }, previews(item)), sentAt(item));
    }
    if (item.role === "system") {
      return h("div", { class: "msg system" }, h("p", { text: item.text }), previews(item));
    }
    const body = h("div", { class: "md" });
    if (item.streaming) {
      streams.set(body, markdownStream(body));
      drawStream(body, item.text);
    } else {
      const remaining = new Set(item.images || []);
      // 只认这条消息附带的引用，Markdown 文本本身不能授权取图。
      function local(alt, target) {
        for (const image of remaining) {
          if (image.source === target) {
            remaining.delete(image);
            return images.preview(key, image, alt);
          }
        }
        return null;
      }
      body.append(markdown(item.text, { local, open: images.open }));
      for (const image of remaining) if (!image.source) body.append(images.preview(key, image));
    }
    if (item.streaming && !item.text) body.append(dots());
    const node = h("div", { class: item.streaming ? "msg assistant is-streaming" : "msg assistant" }, body);
    if (!item.streaming && item.text && navigator.clipboard) {
      const copy = h("button", { class: "msg-action", type: "button", title: t("复制"), "aria-label": t("复制这条回复") }, icon("copy"));
      copy.addEventListener("click", async () => {
        if (await copyText(item.text)) actions.announce(t("已复制"));
      });
      node.append(h("div", { class: "msg-actions" }, copy));
    }
    if (!item.streaming) append(node, [sentAt(item)]);
    return node;
  }

  function tool(item) {
    const expandedItems = expanded.get(key);
    const open = expandedItems && expandedItems.has(item.id);
    const [tone, mark] = TOOL_MARKS[item.status] || TOOL_MARKS.done;
    const status = h("span", { class: `tool-status${tone ? ` tone-${tone}` : ""}` },
      mark ? icon(mark) : h("span", { class: "spinner" }), toolStatusText(item));
    const head = h(
      "button",
      { class: "tool-head", type: "button", "aria-expanded": open ? "true" : "false", on: { click: () => toggle(item.id) } },
      icon(toolIcon(item.kind), "tool-icon"),
      h("span", { class: "tool-kind", text: toolWord(item.kind) }),
      item.title ? h("code", { class: "tool-title", title: item.title, text: item.title }) : h("span", { class: "tool-title" }),
      status,
      icon("chevron", "chevron"),
    );
    const node = h("div", { class: `tool is-${item.status}${open ? " is-open" : ""}` }, head);
    node.append(...previews(item));
    if (open) node.append(toolBody(item));
    return node;
  }

  function toolBody(item) {
    const body = h("div", { class: "tool-body" });
    if (item.truncated) body.append(h("p", { class: "tool-note", text: t("前面的输出已省略，这里只保留最后一段。") }));
    if (!item.output) {
      body.append(h("p", { class: "tool-note", text: item.status === "running" ? t("还没有输出") : t("没有输出") }));
    } else if (item.kind === "file_change" || looksLikeDiff(item.output)) {
      body.append(diffBlock(item.output));
    } else {
      body.append(h("pre", { class: item.stderr ? "output stderr" : "output", text: item.output }));
    }
    return body;
  }

  function toggle(id) {
    const item = store.items(key).get(id);
    if (!item) return;
    const open = expanded.get(key) || new Set();
    if (open.has(id)) open.delete(id);
    else open.add(id);
    if (open.size) expanded.set(key, open);
    else expanded.delete(key);
    place(item);
  }

  function approval(item) {
    const { session, found, ticket, busy } = cardStatus(item);
    const node = h(
      "div",
      { class: ticket ? "approval is-live" : "approval" },
      h(
        "div",
        { class: "approval-head" },
        icon("alert"),
        h("strong", { text: ticket ? t("需要批准") : t("批准请求") }),
        ticket ? h("span", { class: "approval-time", dataset: { expires: String(ticket.expires_at) }, text: countdown(ticket.expires_at) }) : null,
      ),
      h("p", { class: "approval-summary", text: item.summary || t("Agent 请求执行一个操作") }),
      // What the request would do, in the agent's own terms, never parsed.
      item.detail ? h("pre", { class: "approval-detail", text: item.detail }) : null,
    );
    if (ticket && ticket.answerable) {
      const viewedEpoch = epoch;
      const respond = (kind) => actions.respond(kind, session, viewedEpoch, item.approval_id);
      node.append(h(
        "div",
        { class: "approval-actions" },
        h("button", { class: "button primary", type: "button", disabled: busy, on: { click: () => respond("approve") } }, icon("check"), t("批准")),
        h("button", { class: "button", type: "button", disabled: busy, on: { click: () => respond("reject") } }, icon("cross"), t("拒绝")),
      ));
    } else if (ticket) {
      node.append(h("p", { class: "approval-state", text: t("请在 Agent 自己的界面里处理") }));
    } else {
      node.append(h("p", { class: "approval-state", text: resolutionText(item, Boolean(found)) }));
    }
    return node;
  }

  function attention() {
    return h(
      "div",
      { class: "notice-card is-warn" },
      h("div", { class: "notice-head" }, icon("alert"), h("strong", { text: t("Agent 在等待批准") })),
      h("p", { class: "hint", text: t("这个请求没有转到这里，请在 Agent 自己的界面里处理。") }),
    );
  }

  function cardStatus(item) {
    const session = store.selected();
    const found = session && item.approval_id ? session.approvals.find((entry) => entry.approval_id === item.approval_id) : null;
    // A ticket can outlive its expiry until the Bridge's next tick removes it.
    const ticket = found && found.expires_at > Date.now() ? found : null;
    const questions = Array.isArray(item.questions) ? item.questions : [];
    const answerable = Boolean(ticket && ticket.answerable && questions.length && session.capabilities
      && session.capabilities.user_input === "answerable");
    const busy = store.state.deciding.has(item.approval_id) || !store.canControl(session);
    const signature = JSON.stringify([found, Boolean(ticket), answerable, busy, item.resolution]);
    return { session, found, ticket, questions, answerable, busy, signature };
  }

  function input(item) {
    const status = cardStatus(item);
    const viewedEpoch = epoch;
    const node = h(
      "div",
      { class: status.ticket ? "question-card is-live" : "question-card" },
      h(
        "div",
        { class: "notice-head" },
        icon("question"),
        h("strong", { text: status.ticket ? t("Agent 在提问") : t("Agent 的提问") }),
        status.ticket ? h("span", { class: "approval-time", dataset: { expires: String(status.ticket.expires_at) }, text: countdown(status.ticket.expires_at) }) : null,
        status.ticket?.dismissible ? h("button", {
          class: "icon-button dismiss-input", type: "button", disabled: status.busy,
          title: t("标记为已处理，不向 Agent 发送回答"), "aria-label": t("清除提问提醒"),
          on: { click: () => actions.respond("dismiss_input", status.session, viewedEpoch, item.approval_id) },
        }, icon("cross")) : null,
      ),
    );
    if (!status.questions.length) {
      if (item.prompt) node.append(h("p", { class: "question-title", text: item.prompt }));
      if (item.detail) node.append(h("pre", { class: "approval-detail", text: item.detail }));
    }
    if (status.answerable) {
      node.append(questionForm(item, status));
      return node;
    }
    for (const question of status.questions) node.append(questionView(question, (item.answers || {})[question.id], Boolean(status.ticket)));
    if (status.ticket) {
      node.append(h("p", { class: "hint", text: t("这个提问要在 Agent 自己的界面里回答。") }));
    } else if (item.approval_id) {
      drafts.delete(item.approval_id);
      node.append(h("p", { class: "approval-state", text: resolutionText(item, Boolean(status.found)) }));
    }
    return node;
  }

  // Radios keep Codex's first-option default. Multiple choice starts empty
  // and keeps its selections alongside an optional written answer.
  function questionForm(item, status) {
    const draft = drafts.get(item.approval_id) || new Map();
    drafts.set(item.approval_id, draft);
    const viewedEpoch = epoch;
    const submit = h("button", { class: "button primary", type: "submit", disabled: status.busy }, icon("check"), t("提交回答"));
    const chosen = () => {
      const answers = {};
      for (const question of status.questions) {
        const state = draft.get(question.id);
        const values = question.options.filter((_, index) => state.choices.has(index)).map(option => option.label);
        if (state.choices.has("other")) values.push(state.text.trim());
        if (!values.length || values.some(value => !value) || new Set(values).size !== values.length) return null;
        answers[question.id] = values;
      }
      return answers;
    };
    const sync = () => {
      submit.disabled = status.busy || !chosen();
    };
    const form = h("form", {
      class: "question-form",
      on: {
        submit: (event) => {
          event.preventDefault();
          const answers = chosen();
          if (!answers || status.busy) return;
          actions.respond("answer", status.session, viewedEpoch, item.approval_id, answers);
        },
      },
    });
    status.questions.forEach((question, index) => {
      const multi = question.multi === true;
      if (!draft.has(question.id)) {
        const initial = !question.options.length ? ["other"] : multi ? [] : [0];
        draft.set(question.id, { choices: new Set(initial), text: "" });
      }
      const state = draft.get(question.id);
      const group = `question-${item.approval_id}-${index}`;
      const toggle = (choice, checked) => {
        if (!multi) state.choices.clear();
        if (checked) state.choices.add(choice);
        else state.choices.delete(choice);
        sync();
      };
      const control = choice => h("input", {
        type: multi ? "checkbox" : "radio", name: group, checked: state.choices.has(choice),
        on: { change: event => toggle(choice, event.target.checked) },
      });
      const block = h(
        "fieldset",
        { class: "question", disabled: status.busy },
        h("legend", { class: "question-title" }, question.header ? h("span", { class: "question-header", text: question.header }) : null,
          question.title, multi ? h("span", { class: "hint", text: t("（可多选）") }) : null),
      );
      question.options.forEach((option, choice) => {
        block.append(h(
          "label",
          { class: "answer-option" },
          control(choice),
          h("span", { class: "answer-option-text" }, h("span", { class: "answer-option-label", text: option.label }), option.description ? h("span", { class: "answer-option-description", text: option.description }) : null),
        ));
      });
      if (question.other) {
        const withOptions = question.options.length > 0;
        const other = withOptions ? control("other") : null;
        const field = h("input", {
          class: "answer-input",
          type: "text",
          maxLength: 4096,
          value: state.text,
          placeholder: withOptions ? t("其他回答") : t("写下你的回答"),
          "aria-label": withOptions ? t("其他回答") : question.title,
        });
        const pickOther = () => {
          if (other) other.checked = true;
          toggle("other", true);
        };
        field.addEventListener("input", () => {
          state.text = field.value;
          pickOther();
        });
        if (other) {
          field.addEventListener("focus", pickOther);
          other.setAttribute("aria-label", t("其他回答"));
          other.addEventListener("change", () => { if (other.checked) field.focus(); });
          block.append(h("div", { class: "answer-option is-other" }, other, field));
        } else {
          block.append(field);
        }
      }
      form.append(block);
    });
    form.append(h(
      "div",
      { class: "question-actions" },
      submit,
      item.blocking === false ? h("span", { class: "hint", text: t("Agent 没有停下来等这个回答") }) : null,
    ));
    sync();
    return form;
  }

  function questionView(question, answers, live) {
    let after = null;
    if (Array.isArray(answers) && answers.length) {
      after = h("p", { class: "question-answer" }, t("回答："), h("strong", { text: answers.join(LANGUAGE === "zh" ? "；" : "; ") }));
    } else if (live && question.options.length) {
      after = h("ul", { class: "answer-list" }, question.options.map((option) => h("li", { text: option.label })));
    }
    return h(
      "div",
      { class: "question" },
      h("p", { class: "question-title" }, question.header ? h("span", { class: "question-header", text: question.header }) : null, question.title),
      after,
    );
  }

  function turn(item) {
    return h(
      "div",
      { class: `turn tone-${item.status === "completed" ? "ok" : item.status === "interrupted" ? "muted" : "danger"}` },
      h("span", { class: "turn-text", text: outcomeText(item) }),
      item.message ? h("span", { class: "turn-message", text: item.message }) : null,
    );
  }

  function renderTail() {
    const session = store.selected();
    if (presenceOnly(session)) {
      tail.replaceChildren(h("div", { class: "empty" },
        h("p", { class: "hint", text: t("请在原生终端查看对话或继续操作。") })));
      return;
    }
    const transcript = store.items(key);
    const nodesInTail = [];
    if (session) {
      // The console holds every open request, so one without a transcript
      // item, such as one rebuilt after a Bridge restart, is answered here.
      for (const ticket of session.approvals) {
        const id = ticket.approval_id;
        if (transcript.has(`${ticket.kind === "approval" ? "a" : "i"}:${id}`)) continue;
        const item = { type: ticket.kind, approval_id: id, summary: ticket.summary, prompt: ticket.summary };
        const { signature } = cardStatus(item);
        if (fallbackCards.get(id)?.signature !== signature) fallbackCards.set(id, { signature, node: render(item) });
        nodesInTail.push(fallbackCards.get(id).node);
      }
      if (session.attention && !session.approvals.some((ticket) => ticket.kind === "approval")) nodesInTail.push(attention());
    }
    for (const prompt of store.state.pending.get(key) || []) nodesInTail.push(pending(prompt));
    const items = [...transcript.values()].filter((item) => item.type !== "queued");
    const last = items[items.length - 1];
    const streaming = last && last.type === "message" && last.streaming;
    if (session && session.lifecycle === "active" && BUSY.has(session.activity) && !streaming) {
      nodesInTail.push(h("div", { class: "working" }, dots(), session.activity === "starting" ? t("正在启动") : t("工作中")));
    }
    if (session) {
      // Prompts waiting for this turn to end sit by the composer, oldest first.
      const cleared = dismissed.get(key) || new Set();
      for (const item of transcript.values()) {
        if (item.type === "queued" && !cleared.has(item.id)) nodesInTail.push(queued(session, item));
      }
    }
    if (session && !items.length && !nodesInTail.length) {
      nodesInTail.push(h(
        "div",
        { class: "empty" },
        h("p", { class: "empty-title", text: t("还没有新的活动") }),
        h("p", { class: "hint", text: `${t("连接之后的消息、工具调用和批准会出现在这里。")}${LANGUAGE === "zh" ? "" : " "}${historyHint(session)}` }),
      ));
    }
    // 原地保留未变化的卡片；replaceChildren 会让仍在使用的输入框和按钮失焦。
    for (const [id, card] of fallbackCards) {
      if (!nodesInTail.includes(card.node)) fallbackCards.delete(id);
    }
    for (const node of [...tail.children]) if (!nodesInTail.includes(node)) node.remove();
    nodesInTail.forEach((node, index) => {
      if (tail.children[index] !== node) tail.insertBefore(node, tail.children[index] || null);
    });
  }

  // A queued prompt can be sent into the running turn or withdrawn while it
  // waits; one that was not sent can go back to the composer (ADR 0059).
  function queued(session, item) {
    const target = key;
    const failed = item.status === "failed";
    const usable = store.canControl(session) && !store.state.acting.has(item.command_id);
    const button = (text, click, disabled) => h("button", { class: "link-button", type: "button", text, disabled, on: { click } });
    const note = h("p", { class: "msg-state", text: `${item.attachment ? t("带附件 · ") : ""}${queueText(item)}` });
    if (failed) {
      const clear = () => {
        if (!dismissed.has(target)) dismissed.set(target, new Set());
        dismissed.get(target).add(item.id);
        follow(renderTail);
      };
      if (item.text) note.append(button(t("放回输入框"), () => { actions.putBack(target, item.text); clear(); }, false));
      note.append(button(t("移除"), clear, false));
    } else {
      if (actionOf(session, "steer_prompt").state === "available") note.append(button(t("立即发送"), () => actions.steerQueued(session, item), !usable));
      note.append(button(t("撤回"), () => actions.withdraw(session, item), !usable));
    }
    return h("div", { class: `msg user ${failed ? "is-failed" : "is-queued"}` },
      h("div", { class: "bubble", text: item.text || t("附件") }), note);
  }

  function pending(prompt) {
    const target = key;
    const words = {
      sending: t("发送中"), sent: t("已发送"), queued: t("已排队"), unknown: t("结果未知，请查看 Agent"), failed: prompt.reason || t("未送达"),
    };
    const note = h("p", { class: "msg-state", text: words[prompt.status] || "" });
    if (prompt.status === "failed" || prompt.status === "unknown") {
      note.append(h("button", {
        class: "link-button", type: "button", text: t("移除"),
        on: { click: () => store.removePending(target, prompt.commandId) },
      }));
    }
    return h("div", { class: `msg user is-${prompt.status}` }, h("div", { class: "bubble", text: prompt.text }), note);
  }

  function dots() {
    return h("span", { class: "dots", "aria-hidden": "true" }, h("i"), h("i"), h("i"));
  }

  function hero() {
    const commands = ["deskhelm codex", "deskhelm agent claude", "deskhelm agent grok", "deskhelm simulate"];
    return h(
      "div",
      { class: "hero" },
      h("img", { src: "/assets/icon.svg", alt: "", width: "40", height: "40" }),
      h("h2", { text: t("还没有可交互的会话") }),
      h("p", { text: t("从会话菜单新建会话，或在电脑的项目目录启动 Agent。") }),
      h("div", { class: "commands" }, commands.map((command) => h("code", { text: command }))),
    );
  }

  // Updates -----------------------------------------------------------

  function follow(update) {
    const stick = nearBottom(scroller);
    update();
    if (stick) scroller.scrollTop = scroller.scrollHeight;
    else jump.hidden = false;
  }

  function flushStreaming() {
    timer = 0;
    follow(() => {
      for (const id of dirty) {
        const item = store.items(key).get(id);
        if (!item) continue;
        const body = streamBody(item);
        if (body) drawStream(body, item.text);
        else place(item);
      }
      dirty.clear();
    });
  }

  function streamBody(item) {
    const node = item.type === "message" ? nodes.get(item.id) : null;
    const body = node ? node.querySelector(".md") : null;
    return body && streams.has(body) ? body : null;
  }

  // Drawing costs grow with the text drawn again, so a long open block or tool
  // output is redrawn less often.
  function streamDelay(item) {
    const body = streamBody(item);
    const size = body ? streams.get(body).open(item.text) : (item.type === "message" ? item.text : item.output).length;
    return Math.min(MAX_STREAM_RENDER_MS, STREAM_RENDER_MS + Math.floor(size / 64));
  }

  function pruneViews() {
    const sessions = store.state.sessions;
    for (const sessionKey of positions.keys()) if (!sessions.has(sessionKey)) positions.delete(sessionKey);
    for (const views of [expanded, dismissed]) {
      for (const [sessionKey, ids] of views) {
        const items = store.items(sessionKey);
        for (const id of ids) if (!items.has(id)) ids.delete(id);
        if (!ids.size) views.delete(sessionKey);
      }
    }
    const openInputs = new Set();
    for (const session of sessions.values()) {
      for (const ticket of session.approvals) if (ticket.kind === "input") openInputs.add(ticket.approval_id);
    }
    for (const id of drafts.keys()) if (!openInputs.has(id)) drafts.delete(id);
  }

  store.on("snapshot", () => {
    pruneViews();
    renderAll();
  });
  store.on("selection", renderAll);
  store.on("patch", ({ key: changed, op, id }) => {
    if (op === "remove") {
      for (const views of [expanded, dismissed]) {
        const ids = views.get(changed);
        if (ids) {
          ids.delete(id);
          if (!ids.size) views.delete(changed);
        }
      }
    }
    if (changed !== key || presenceOnly(store.selected())) return;
    const item = store.items(key).get(id);
    if (op === "append" && item && nodes.has(id)) {
      dirty.add(id);
      if (!timer) timer = setTimeout(() => requestAnimationFrame(flushStreaming), streamDelay(item));
      return;
    }
    const arrived = op === "upsert" && item && !nodes.has(id);
    follow(() => {
      if (op === "remove") {
        if (nodes.has(id)) {
          images.release(nodes.get(id));
          nodes.get(id).remove();
        }
        nodes.delete(id);
        cardStates.delete(id);
      } else if (item) {
        dirty.delete(id);
        place(item);
      }
      renderTail();
    });
    // The transcript is not a live region, so the few changes worth hearing are said once.
    if (arrived && item.type === "approval") actions.announce(t("有新的批准请求"));
    else if (arrived && item.type === "input") actions.announce(t("Agent 在提问"));
    else if (arrived && item.type === "turn") actions.announce(outcomeText(item));
    else if (op === "upsert" && item && item.type === "queued" && item.status === "failed") actions.announce(queueText(item));
  });
  const refreshApprovals = () => {
    if (presenceOnly(store.selected())) return;
    for (const item of store.items(key).values()) {
      if ((item.type === "approval" || item.type === "input") && cardStates.get(item.id) !== cardStatus(item).signature) place(item);
    }
  };
  const refreshSession = () => {
    if (!store.selected()) {
      renderAll();
      return;
    }
    follow(() => {
      refreshApprovals();
      renderTail();
    });
  };
  store.on("sessions", () => {
    pruneViews();
    refreshSession();
  });
  store.on("connection", refreshSession);
  store.on("approvals", () => {
    refreshApprovals();
    renderTail();
  });
  store.on("pending", (changed) => {
    if (changed === key) follow(renderTail);
  });
  store.on("acting", () => follow(renderTail));
  renderAll();
}
