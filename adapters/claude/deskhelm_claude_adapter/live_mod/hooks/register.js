const maxText = 64 * 1024;
const maxDetail = 8 * 1024;
const maxTitle = 2 * 1024;
const maxOutput = 8 * 1024;
// The stream-json driver titles a tool from the same fields in this order.
const titleFields = ["command", "file_path", "notebook_path", "pattern", "path", "url", "query", "description"];
const effortLevels = ["low", "medium", "high", "xhigh", "max"];
const maxModels = 40;
const staleScope = {};

const registry = "";
let connection;

async function connect($, id) {
  if (registry) {
    const reply = await $.http.fetch("http://localhost/register", {
      method: "POST", socketPath: registry,
      headers: { "Content-Type": "application/json", "X-DeskHelm-Launch": "register" },
      body: JSON.stringify({ session_id: id }),
    });
    if (!reply.ok) return null;
    const target = JSON.parse(reply.text);
    if (!target.foreground) {
      return target.socketPath?.startsWith("/") && target.token ? target : null;
    }
  }
  const [socketPath, token] = await Promise.all([
    $.env.get("DESKHELM_CLAUDE_LIVE_SOCKET"),
    $.env.get("DESKHELM_CLAUDE_LIVE_TOKEN"),
  ]);
  return socketPath?.startsWith("/") && token ? { socketPath, token } : null;
}
let timer;
let current;
let sequence = 0;
let retiredId;
let pickingSession = false;
let polling = false;
let retryTicks = 0;
let retryDelay = 1;

function retryLater() {
  retryTicks = retryDelay;
  retryDelay = Math.min(16, retryDelay * 2);
}
let eventTail = Promise.resolve();
let eventCount = 0;
const maxImageChars = 4 * Math.ceil(8 * 1024 * 1024 / 3);
let pendingImageChars = 0;

async function post($, path, scope, data = {}) {
  try {
    const response = await $.http.fetch("http://localhost" + path, {
      method: "POST",
      socketPath: connection.socketPath,
      headers: {
        "Content-Type": "application/json",
        "X-DeskHelm-Launch": connection.token,
      },
      body: JSON.stringify({ ...data, session_id: scope.id, selection: scope.number }),
    });
    if (response.status === 409) return staleScope;
    return response.ok ? JSON.parse(response.text) : null;
  } catch {
    return null;
  }
}

function event($, scope, type, data = {}, content) {
  if (eventCount >= 64) {
    // A stalled link must not stall the terminal or buffer its transcript.
    scope.ready = false;
    return Promise.resolve(null);
  }
  eventCount += 1;
  // 图片单独传输，普通事件只带当前选择下的一次性引用。
  const images = [];
  if (Array.isArray(content)) {
    for (const block of content) {
      const bytes = block?.type === "image" && block.source?.type === "base64" && block.source.data;
      if (typeof bytes !== "string" || !bytes || bytes.length > maxImageChars
          || pendingImageChars + bytes.length > 2 * maxImageChars) continue;
      images.push(bytes);
      pendingImageChars += bytes.length;
      if (images.length === 8) break;
    }
  }
  const submitted = eventTail.then(async () => {
    const refs = [];
    for (const bytes of images) {
      const result = await post($, "/image", scope, { data: bytes });
      pendingImageChars -= bytes.length;
      if (typeof result?.ref === "string") refs.push(result.ref);
    }
    return post($, "/event", scope, { type, ...data, ...(refs.length ? { images: refs } : {}) });
  });
  eventTail = submitted.then(() => { eventCount -= 1; });
  return submitted;
}

function show($, scope, type, data, content) {
  // Replies and tool progress only inform the operator. A slow link drops them
  // while there is still room for the events that keep the binding.
  if (eventCount < 48) void event($, scope, type, data, content);
}

function retire($, scope) {
  if (current !== scope) return;
  current = undefined;
  retiredId = scope.id;
  void event($, scope, "end");
}

async function modelRow($) {
  const rows = await $.config.list();
  return rows.find(row => row?.key === "model" && row.kind === "choice" && Array.isArray(row.options));
}

async function pinnedEffort($) {
  try {
    return (await $.env.get("CLAUDE_CODE_EFFORT_LEVEL")) || "";
  } catch {
    return "";
  }
}

// The effort a session runs at before a turn reports it: the level the
// environment pins, or unknown.
function knownEffort(scope) {
  return effortLevels.includes(scope.pinned) ? scope.pinned : "";
}

async function controls($, pinned) {
  const names = ["interrupt", "steer", "questions"];
  try {
    const [row, commands] = await Promise.all([modelRow($), $.command.list()]);
    if (row && !row.isLocked) names.push("model");
    // With CLAUDE_CODE_EFFORT_LEVEL set, /effort changes only the saved
    // default and the session keeps the pinned level.
    if (!pinned && commands.some(command => command.name === "effort" && command.source === "builtin")) {
      names.push("effort");
    }
  } catch {
    // Settings the mod cannot read stay with the terminal.
  }
  return names;
}

async function publishCatalog($, scope) {
  try {
    const [row, resolved] = await Promise.all([modelRow($), $.session.model()]);
    if (!row || current !== scope || !scope.ready) return;
    const catalog = { model: row.value, options: row.options.slice(0, maxModels), resolved, effort: scope.effort };
    const text = JSON.stringify(catalog);
    if (text === scope.catalog) return;
    scope.catalog = text;
    void event($, scope, "catalog", catalog);
  } catch {
    // Android and Web keep the last catalog they read.
  }
}

// The status line's figures, for the command the host runs (ADR 0073).
async function publishUsage($, scope) {
  try {
    const [usage, model] = await Promise.all([$.session.usage(), $.session.model()]);
    if (current === scope && scope.ready) {
      show($, scope, "usage", { model, context: usage.context, limits: usage.rateLimits.slice(0, 8) });
    }
  } catch {
    // The host still runs the command without them.
  }
}

async function select($, id) {
  const [cwd, surfaces] = await Promise.all([$.session.cwd(), $.session.surfaces()]);
  if (surfaces[0] !== "terminal" || await $.session.id() !== id) return;
  const pinned = await pinnedEffort($);
  const available = await controls($, pinned);
  if (await $.session.id() !== id || id === retiredId || pickingSession) return;
  // Keep the active turn, never transfer a command or permission to a new selection.
  const scope = { id, number: ++sequence, ready: false, selecting: true,
    turn: current?.turn, tools: new Map(), pinned };
  scope.effort = knownEffort(scope);
  current = scope;
  retiredId = undefined;
  const response = await event($, scope, "select", {
    cwd, approvals: true, controls: available, turn_id: scope.turn,
  });
  if (current !== scope) return;
  scope.selecting = false;
  scope.ready = response !== null && response !== staleScope;
  if (scope.ready) {
    void publishUsage($, scope);
    await publishCatalog($, scope);
  } else retryLater();
}

async function poll($) {
  if (polling) return;
  if (retryTicks > 0) {
    retryTicks -= 1;
    return;
  }
  polling = true;
  try {
    const id = await $.session.id();
    if (!connection) connection = await connect($, id);
    if (!connection) return retryLater();
    if (current && current.id !== id) retire($, current);
    if (id === retiredId) return;
    if (!current?.ready && !pickingSession) await select($, id);
    const scope = current;
    if (!scope?.ready) return;
    if (scope.steerAfterTurn && !scope.turn && !scope.submitting && !scope.configuring && !pickingSession) {
      void submitHeld($, scope);
    }
    let proof;
    if (scope.verify) {
      const [cwd, surfaces] = await Promise.all([$.session.cwd(), $.session.surfaces()]);
      if (current !== scope || await $.session.id() !== scope.id || pickingSession) return;
      proof = { cwd, terminal: surfaces[0] === "terminal" };
    }
    const response = await post($, "/poll", scope, {
      ...proof,
      busy: Boolean(pickingSession || scope.turn || scope.submitting || scope.configuring || scope.tools.size
        || scope.steer || scope.steerAfterTurn),
      wait: true,
    });
    if (current !== scope) return;
    if (response === staleScope || response === null) {
      if (response === staleScope) scope.ready = false;
      retryLater();
      return;
    }
    retryDelay = 1;
    scope.verify = response.verify === true;
    if (response?.command?.kind === "prompt") void submit($, scope, response.command);
    else if (response?.command?.kind === "configure") void configure($, scope, response.command);
    else if (response?.command?.kind === "interrupt") void interrupt($, scope, response.command);
    else if (response?.command?.kind === "steer") void steer($, scope, response.command);
  } catch {
    retryLater();
    // The native terminal remains available when the mod API is unavailable.
  } finally {
    polling = false;
  }
}

async function initialize($) {
  try {
    if (timer) return;
    timer = $.clock.every(300, () => { void poll($); });
    void poll($);
  } catch {
    // Claude can decline any mod capability under its own settings.
  }
}

async function submit($, scope, command) {
  const { id, text } = command;
  if (typeof id !== "string") return;
  let status = "undelivered";
  try {
    if (current === scope && scope.ready && !pickingSession && !scope.turn && !scope.submitting && !scope.configuring
        && !scope.tools.size && !scope.steer && !scope.steerAfterTurn
        && typeof text === "string" && text.trim() && !text.trimStart().startsWith("/")
        && await $.session.id() === scope.id && current === scope && !pickingSession && !scope.turn) {
      scope.submitting = { id };
      status = "unknown";
      const submitted = await $.prompt.submit({ text, asUser: true });
      if (submitted?.drop) status = "undelivered";
      else if (typeof submitted?.text === "string") status = "accepted";
    }
  } catch {
    // There is no safe retry after handing a command to the vendor.
  } finally {
    await eventTail;
    await post($, "/result", scope, { id, status });
    if (scope.submitting?.id === id) scope.submitting = undefined;
  }
}

async function configure($, scope, command) {
  const { id } = command;
  if (typeof id !== "string") return;
  let status = "undelivered";
  try {
    if (current === scope && scope.ready && !pickingSession && !scope.turn && !scope.submitting && !scope.configuring
        && !scope.tools.size && await $.session.id() === scope.id) {
      scope.configuring = { id };
      status = "unknown";
      if ("model" in command) {
        // The /config row switches without the terminal's cache prompt, which
        // nobody could answer from here. Claude keeps it for new sessions too.
        const changed = await $.config.set({ key: "model", value: command.model ?? "default" });
        if (changed?.deny) {
          status = "undelivered";
          return;
        }
        // Claude keeps an effort level per model; the next turn reports it.
        scope.effort = knownEffort(scope);
      }
      if ("effort" in command) {
        await $.command.run({ command: "effort", args: command.effort ?? "auto" });
        scope.effort = command.effort ?? "";
      }
      status = "accepted";
    }
  } catch {
    // There is no safe retry after handing a change to the vendor.
  } finally {
    if (scope.configuring?.id === id) {
      await publishCatalog($, scope);
      scope.configuring = undefined;
    }
    await eventTail;
    await post($, "/result", scope, { id, status });
  }
}

async function interrupt($, scope, command) {
  const { id } = command;
  if (typeof id !== "string") return;
  let status = "undelivered";
  try {
    if (current === scope && scope.ready && scope.turn && scope.turn === command.turn_id) {
      status = "unknown";
      await $.turn.abort({ turnId: scope.turn });
      status = "accepted";
    }
  } catch {
    // Esc still interrupts in the terminal.
  } finally {
    await eventTail;
    await post($, "/result", scope, { id, status });
  }
}

// Hold a prompt sent now. It joins the running turn after its next tool batch,
// or goes in as a prompt once the turn ends (ADR 0059).
async function steer($, scope, command) {
  const { id, text } = command;
  if (typeof id !== "string") return;
  let status = "undelivered";
  if (current === scope && scope.ready && scope.turn && scope.turn === command.turn_id && !scope.steer
      && !scope.steerAfterTurn && typeof text === "string" && text.trim()) {
    scope.steer = { id, text };
    status = "accepted";
  }
  await eventTail;
  await post($, "/result", scope, { id, status });
}

async function submitHeld($, scope) {
  const held = scope.steerAfterTurn;
  scope.steerAfterTurn = undefined;
  scope.submitting = { id: held.id };
  let entered = false;
  try {
    if (await $.session.id() === scope.id && current === scope) {
      const submitted = await $.prompt.submit({ text: held.text, asUser: true });
      entered = !submitted?.drop && typeof submitted?.text === "string";
    }
  } catch {
    // The terminal stays usable; the host reports that the message did not go in.
  } finally {
    if (scope.submitting?.id === held.id) scope.submitting = undefined;
    if (!entered) void event($, scope, "steer_dropped", { id: held.id });
  }
}

function approvalDetail(tool, input) {
  if (tool === "AskUserQuestion") {
    // PermissionRequest has no tool id. Match the entire ordered group to
    // exactly one pending main-loop call, without sending unrelated input.
    if (!Array.isArray(input?.questions) || input.answers || !input.questions.length || input.questions.length > 8
        || input.questions.some(q => !q || q.secret || q.isSecret || !Array.isArray(q.options)
          || q.options.length > 16 || q.options.some(option => !option))) return;
    return JSON.stringify(input.questions.map(q => [
      q.question, q.header, q.multiSelect === true,
      q.options.map(option => [option.label, option.description]),
    ]));
  }
  if (tool === "Bash" || tool === "PowerShell") return input?.command;
  if (tool === "Read" || tool === "Write" || tool === "Edit" || tool === "MultiEdit") return input?.file_path;
  if (tool === "NotebookEdit") return input?.notebook_path;
  return undefined;
}

function toolTitle(input) {
  for (const field of titleFields) {
    const value = input?.[field];
    if (typeof value === "string" && value.trim()) return value.trim().slice(0, maxTitle);
  }
  return "";
}

function resultText(content) {
  if (typeof content === "string") return content.slice(0, maxOutput);
  if (!Array.isArray(content)) return "";
  return content.filter(item => item?.type === "text" && typeof item.text === "string")
    .map(item => item.text).join("").slice(0, maxOutput);
}

function permissionEnded($, scope, tool, why) {
  const ticket = tool.ticket;
  if (!ticket) return;
  tool.ticket = undefined;
  ticket.finish();
  void event($, scope, "permission_end", { id: ticket.id, reason: why });
}

async function offerPermission($, next, scope, tool, input) {
  let finish;
  const ended = new Promise(resolve => { finish = resolve; });
  const ticket = { id: tool.id, finish };
  tool.ticket = ticket;
  const cancelled = () => permissionEnded($, scope, tool, "cancelled");
  next.signal.addEventListener("abort", cancelled, { once: true });
  try {
    await eventTail;
    let response;
    const asking = tool.name === "AskUserQuestion";
    const request = asking ? { questions: input.questions } : { detail: tool.detail };
    // One exchange stays within the HTTP call's limit. While the terminal's
    // dialog waits, the host keeps the card open and the mod asks again.
    do {
      if (tool.ticket !== ticket || current !== scope || next.signal.aborted) return;
      response = await Promise.race([
        post($, "/permission", scope, { id: ticket.id, tool: tool.name, ...request }),
        ended,
      ]);
    } while (response?.wait === true);
    if (asking) {
      if (!response?.answers || !input.questions.every(q => typeof response.answers[q.question] === "string")) return;
    } else if (response?.decision !== "approve" && response?.decision !== "reject") return;
    const valid = await $.session.id() === scope.id
      && current === scope && tool.ticket === ticket && !next.signal.aborted;
    if (!valid) {
      void post($, "/permission-result", scope, { id: ticket.id, status: "undelivered" });
      return;
    }
    void post($, "/permission-result", scope, { id: ticket.id, status: "accepted" });
    if (asking) {
      return { decision: { behavior: "allow", updatedInput: { ...input, answers: response.answers } } };
    }
    if (response.decision === "approve") return { decision: { behavior: "allow" } };
    return { decision: { behavior: "deny", message: "Rejected in DeskHelm." } };
  } finally {
    next.signal.removeEventListener("abort", cancelled);
    if (tool.ticket === ticket) tool.ticket = undefined;
  }
}

export function register(on) {
  on("session.start", ($, e, next) => {
    if (e.isInteractive === true && e.surface === "terminal") void initialize($);
    return next(e);
  });

  on("session.end", ($, e, next) => {
    if (current?.id === e.sessionId) {
      retire($, current);
      if (e.reason !== "clear" && e.reason !== "resume") timer?.cancel();
    }
    return next(e);
  });

  on("command.run", async ($, e, next) => {
    if (e.command === "effort") {
      const result = await next(e);
      const scope = current;
      const level = e.args.trim();
      if (scope?.ready && !scope.pinned && (effortLevels.includes(level) || level === "auto")) {
        scope.effort = level === "auto" ? "" : level;
        void publishCatalog($, scope);
      }
      return result;
    }
    if (e.command !== "resume" && e.command !== "clear") return next(e);
    pickingSession = true;
    try {
      return await next(e);
    } finally {
      pickingSession = false;
    }
  }).catch(($, e, next) => next(e));

  on("session.append", { door: "prompt" }, ($, e, next) => {
    const scope = current;
    if (scope?.ready && !e.agentId && !e.message.isMeta && e.message.type === "user") {
      const text = e.message.content
        .filter(block => block.type === "text" && typeof block.text === "string")
        .map(block => block.text).join("\n").slice(0, maxText);
      if (e.origin?.kind === "composer" && (text || e.message.content.some(block => block.type === "image"))) {
        void event($, scope, "user", { text }, e.message.content);
      } else if (text && scope.submitting && !scope.submitting.observed
          && e.origin?.kind === "plugin" && e.origin.name === "deskhelm-live" && e.origin.asUser === true) {
        scope.submitting.observed = text;
        void event($, scope, "user", { text, command_id: scope.submitting.id });
      }
    }
    return next(e);
  }).catch(($, e, next) => next(e));

  // A subagent runs in the background unless told otherwise, so its rows also
  // come while no main turn runs. They go to the operator marked with its id.
  on("agent.spawn", async ($, e, next) => {
    const started = await next(e);
    const scope = current;
    if (scope?.ready && typeof started?.agentId === "string") {
      // A woken subagent is started with a notice, not with its task.
      void event($, scope, "agent", e.resume ? { agent: started.agentId, status: "running" } : {
        agent: started.agentId, parent: e.parentAgentId, name: e.name || e.description,
        role: e.subagentType, task: String(e.prompt ?? "").slice(0, maxDetail),
      });
    }
    return started;
  }).catch(($, e, next) => next(e));

  // Claude Code keeps each block of a response as its own row, once the block
  // is complete. Rows are read as stored, after any rewrite by another hook.
  on("session.append", { door: "response" }, async ($, e, next) => {
    const stored = await next(e);
    const scope = current;
    const message = stored?.message;
    // A stand-in such as an API error is the engine's and has no request role.
    const agent = e.agentId;
    if (scope?.ready && (agent || scope.turn) && e.origin?.kind === "model"
        && message?.role === "assistant" && Array.isArray(message.content)) {
      for (const block of message.content) {
        if (block?.type === "text" && typeof block.text === "string" && block.text.trim()) {
          show($, scope, "reply", { agent, text: block.text.slice(0, maxText) });
        } else if (block?.type === "thinking" && typeof block.thinking === "string" && block.thinking.trim()) {
          // Visible thinking text, such as the notes a gateway like Magpie
          // relays between tool calls, goes with the replies. Hidden thinking
          // and signatures stay with Claude (ADR 0060).
          show($, scope, "reply", { agent, text: block.thinking.slice(0, maxText) });
        } else if (block?.type === "tool_use" && typeof block.id === "string" && typeof block.name === "string") {
          show($, scope, "tool_start", { agent, id: block.id, tool: block.name, title: toolTitle(block.input) });
        }
      }
    }
    return stored;
  }).catch(($, e, next) => next(e));

  on("session.append", { door: "tool-result" }, async ($, e, next) => {
    const stored = await next(e);
    const scope = current;
    const content = stored?.message?.content;
    const agent = e.agentId;
    if (scope?.ready && (agent || scope.turn) && Array.isArray(content)) {
      for (const block of content) {
        if (block?.type === "tool_result" && typeof block.tool_use_id === "string") {
          // A refused tool is an error result like any failure.
          show($, scope, "tool_end", {
            agent, id: block.tool_use_id, failed: block.is_error === true, output: resultText(block.content),
          }, block.is_error ? undefined : block.content);
        }
      }
    }
    return stored;
  }).catch(($, e, next) => next(e));

  // A prompt sent now joins the running turn as a user row after the tool
  // results, where Claude puts a message typed mid-turn (ADR 0059).
  on("classic.PostToolBatch", async ($, e, next) => {
    const scope = current;
    const held = scope?.steer;
    if (held && scope.ready && scope.turn && !e.agent_id && e.session_id === scope.id) {
      scope.steer = undefined;
      try {
        const stored = await $.session.append({ message: { type: "user", content: [{ type: "text", text: held.text }] } });
        if (stored?.deny) {
          scope.steer = held;
        } else {
          void event($, scope, "steered", { id: held.id });
          // Claude shows the row to the model only; the terminal says where the reply's cue came from.
          Promise.resolve($.ui.toast(`DeskHelm 已插入：${held.text.slice(0, 120)}`, { timeoutMs: 8000 })).catch(() => {});
        }
      } catch {
        scope.steer = held;
      }
    }
    return next(e);
  }).catch(($, e, next) => next(e));

  // A switch from the terminal, the /config menu, a fallback or a resume.
  on("classic.PostModelSwitch", ($, e, next) => {
    const scope = current;
    if (scope?.ready && !scope.configuring) {
      // Claude keeps an effort level per model; the next turn reports it.
      scope.effort = knownEffort(scope);
      void publishCatalog($, scope);
    }
    return next(e);
  }).catch(($, e, next) => next(e));

  // The level a main turn ran at, after the environment and any downgrade
  // for the model.
  on("classic.Stop", ($, e, next) => {
    const scope = current;
    const level = e.effort?.level;
    if (scope?.ready && !e.agent_id && e.session_id === scope.id && effortLevels.includes(level)
        && level !== scope.effort) {
      scope.effort = level;
      void publishCatalog($, scope);
    }
    return next(e);
  }).catch(($, e, next) => next(e));

  // After each main turn, and when a rate-limit window moves a whole point.
  on("session.measure", ($, e, next) => {
    if (current?.ready) void publishUsage($, current);
    return next(e);
  }).catch(($, e, next) => next(e));

  on("turn.start", ($, e, next) => {
    if (current?.ready && e.agentId) void event($, current, "agent", { agent: e.agentId, status: "running" });
    if (current && !e.agentId) {
      current.turn = e.turnId;
      current.failure = "";
      const data = { turn_id: e.turnId };
      if (current.submitting?.observed && current.submitting.observed === e.text) {
        data.command_id = current.submitting.id;
      }
      if (current.ready || current.selecting) void event($, current, "turn_start", data);
    }
    return next(e);
  });

  // Claude Code 2.1.312 leaves turn.complete.answer empty on API failures.
  // StopFailure carries the visible message after retries are exhausted.
  on("classic.StopFailure", ($, e, next) => {
    const scope = current;
    if (scope?.ready && scope.turn && !e.agent_id && e.session_id === scope.id) {
      const text = e.last_assistant_message || e.error_details || e.error;
      if (typeof text === "string") scope.failure = text.slice(0, 4096);
    }
    return next(e);
  }).catch(($, e, next) => next(e));

  on("turn.complete", ($, e, next) => {
    const scope = current;
    if (scope?.ready && e.agentId) {
      const status = e.reason === "aborted" ? "interrupted" : e.reason === "error" ? "failed" : "completed";
      void event($, scope, "agent", { agent: e.agentId, status });
    }
    if (scope?.turn === e.turnId && !e.agentId) {
      for (const tool of scope.tools.values()) permissionEnded($, scope, tool, "cancelled");
      scope.tools.clear();
      scope.turn = undefined;
      if (scope.steer) {
        // No tool batch came after it; it goes in as a prompt once the turn ends.
        scope.steerAfterTurn = scope.steer;
        scope.steer = undefined;
      }
      if (scope.ready || scope.selecting) {
        void event($, scope, "turn_complete", {
          turn_id: e.turnId,
          reason: e.reason,
          failure: e.reason === "error" ? scope.failure : "",
          answer: typeof e.answer === "string" ? e.answer.slice(0, maxText) : "",
        });
      }
      scope.failure = "";
    }
    return next(e);
  });

  on("tool.call", async ($, e, next) => {
    const scope = current;
    const detail = approvalDetail(e.tool, e);
    if (!scope?.turn || e.agentId || next.origin.plugin !== "engine" || !e.tool_use_id
        || typeof detail !== "string" || !detail || detail.length > (e.tool === "AskUserQuestion" ? maxText : maxDetail)
        || scope.tools.size >= 32) {
      return next(e);
    }
    const tool = { id: e.tool_use_id, name: e.tool, detail };
    scope.tools.set(tool.id, tool);
    try {
      return await next(e);
    } finally {
      permissionEnded($, scope, tool, "native");
      scope.tools.delete(tool.id);
    }
  }).catch(($, e, next) => next(e));

  on("classic.PermissionRequest", async ($, e, next) => {
    const scope = current;
    if (!scope?.turn || !scope.ready || e.session_id !== scope.id || e.agent_id || next.signal.aborted) {
      return next(e);
    }
    const detail = approvalDetail(e.tool_name, e.tool_input);
    const matches = [...scope.tools.values()].filter(tool => tool.name === e.tool_name && tool.detail === detail);
    if (matches.length !== 1 || matches[0].ticket || matches[0].offered) return next(e);
    const [tool] = matches;
    tool.offered = true;
    // Claude's existing permission hooks settle first. The native dialog is
    // still serviced by Claude while DeskHelm waits for a one-shot response.
    const native = await next(e);
    if (native?.decision || native?.block || native?.preventContinuation
        || current !== scope || !scope.ready || scope.tools.get(tool.id) !== tool || next.signal.aborted) {
      return native;
    }
    const decision = await offerPermission($, next, scope, tool, e.tool_input);
    return decision ? { ...native, ...decision } : native;
  }).catch(($, e, next) => next(e));
}
