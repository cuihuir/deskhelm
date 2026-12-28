// The page's state and the only code that changes it. Views subscribe to
// topics and read state; they never change it directly.
//
// The server sends one snapshot, then ordered "sessions" and "patch" events,
// each with a revision. An event at or below the snapshot's revision is
// already in the snapshot and is dropped (ADR 0044).

import { presenceOnly } from "./text.js";

const SELECTION_KEY = "deskhelm-web-selection";
const MAX_REMOVED_SESSIONS = 64;
const MAX_PENDING_PROMPTS = 16;

export function createStore() {
  const listeners = new Map();
  // A Bridge restart can temporarily remove the entire session list.
  const removedSessions = new Set();
  const state = {
    stream: "connecting", // connecting, open, lost, signed_out
    connected: false, // the web process's Bridge connection
    epoch: "",
    rev: 0,
    notice: "",
    focus: null,
    sessions: new Map(),
    transcripts: new Map(),
    selected: null,
    // The session the user last chose; it is shown again whenever it is present.
    preferred: storageGet(SELECTION_KEY),
    search: "",
    pending: new Map(), // session key -> prompts sent from this page
    unknown: new Set(), // sessions with a control response missing from this page
    deciding: new Set(), // approval ids in flight from this page
    acting: new Set(), // queued prompt ids being withdrawn or sent now from this page
    catalogs: new Map(), // session key -> {status: "loading" | "ready" | "failed", data}
    seen: new Map(), // session key -> the updated_at the user last saw
    ui: { details: false, agents: false, drawer: false, menu: false },
  };

  function on(topic, listener) {
    if (!listeners.has(topic)) listeners.set(topic, new Set());
    listeners.get(topic).add(listener);
  }

  function emit(topic, detail) {
    for (const listener of listeners.get(topic) || []) {
      try {
        listener(detail);
      } catch (error) {
        // One view that fails must not stop the others or the stream.
        console.error(error);
      }
    }
  }

  // Server ------------------------------------------------------------

  function applySnapshot(payload) {
    if (typeof payload.epoch !== "string" || !payload.epoch || !Number.isSafeInteger(payload.rev)) return false;
    if (payload.epoch === state.epoch) {
      // A reconnect may return the same snapshot when nothing changed.
      if (payload.rev <= state.rev) return payload.rev === state.rev;
    }
    if (payload.epoch !== state.epoch) {
      for (const prompts of state.pending.values()) {
        for (const prompt of prompts) {
          if (prompt.status === "sending") prompt.status = "unknown";
        }
      }
      state.deciding.clear();
      state.acting.clear();
      state.catalogs.clear();
      // Another Bridge or web process: what is listed now counts as seen.
      state.seen.clear();
    }
    state.epoch = payload.epoch;
    state.rev = payload.rev;
    state.transcripts = new Map();
    for (const [key, items] of Object.entries(payload.transcripts || {})) {
      state.transcripts.set(key, new Map(items.map((item) => [item.id, item])));
    }
    readSessions(payload);
    settlePending();
    ensureSelection();
    emit("snapshot");
    return true;
  }

  function applySessions(payload) {
    if (!fresh(payload)) return;
    readSessions(payload);
    ensureSelection();
    emit("sessions");
  }

  function applyPatch(payload) {
    if (!fresh(payload)) return;
    let items = state.transcripts.get(payload.key);
    if (!items) {
      items = new Map();
      state.transcripts.set(payload.key, items);
    }
    const id = patchItems(items, payload);
    const session = state.sessions.get(payload.key);
    if (session) {
      if (typeof payload.preview === "string") session.preview = payload.preview;
      if (payload.updated_at) session.updated_at = payload.updated_at;
      if (payload.key === state.selected) state.seen.set(payload.key, session.updated_at);
    }
    if (payload.op === "upsert" && (id.startsWith("m:") || id.startsWith("q:"))) settlePending(payload.key);
    emit("patch", { key: payload.key, op: payload.op, id });
    if (session && (typeof payload.preview === "string" || payload.updated_at)) emit("preview", payload.key);
  }

  function fresh(payload) {
    if (state.stream !== "open" || !Number.isSafeInteger(payload.rev) || payload.rev <= state.rev) return false;
    if (payload.rev !== state.rev + 1 || (payload.epoch && payload.epoch !== state.epoch)) {
      // Every event reaches every page in order, so a skipped revision means
      // something was lost; the stream starts again from a snapshot.
      emit("gap");
      return false;
    }
    state.rev = payload.rev;
    return true;
  }

  function readSessions(payload) {
    state.connected = Boolean(payload.connected);
    state.notice = payload.notice || "";
    state.focus = payload.focus || null;
    const next = new Map();
    for (const session of payload.sessions || []) next.set(session.key, session);
    for (const key of next.keys()) removedSessions.delete(key);
    for (const key of state.sessions.keys()) if (!next.has(key)) removedSessions.add(key);
    while (removedSessions.size > MAX_REMOVED_SESSIONS) {
      removedSessions.delete(removedSessions.values().next().value);
    }
    state.sessions = next;
    for (const entries of [state.transcripts, state.catalogs, state.seen]) {
      for (const key of entries.keys()) if (!next.has(key)) entries.delete(key);
    }
    for (const entries of [state.pending, state.unknown]) {
      for (const key of entries.keys()) if (!retainsSession(key)) entries.delete(key);
    }
    // Activity from before the page opened, or in the open session, is seen.
    for (const [key, session] of next) {
      if (!state.seen.has(key) || key === state.selected) state.seen.set(key, session.updated_at);
    }
  }

  function unseen(session) {
    return session.key !== state.selected && session.updated_at > (state.seen.get(session.key) || 0);
  }

  function setStream(value) {
    if (state.stream === value) return;
    state.stream = value;
    emit("connection");
  }

  // Selection ---------------------------------------------------------

  function canSelect(key) {
    const session = state.sessions.get(key);
    return Boolean(session && !presenceOnly(session));
  }

  // A session that leaves for a moment, as during a Bridge restart, comes
  // back into view when it returns; the fallback is never stored.
  function ensureSelection() {
    let next = state.selected;
    if (canSelect(state.preferred)) {
      next = state.preferred;
    } else if (!canSelect(next)) {
      const sessions = [...state.sessions.values()].filter((session) => !presenceOnly(session));
      const focused = canSelect(state.focus) ? state.focus : null;
      const waiting = sessions.find((session) => session.approvals.length);
      const latest = sessions.sort((a, b) => b.updated_at - a.updated_at)[0];
      next = focused || (waiting || latest || {}).key || null;
    }
    if (next !== state.selected) {
      if (next) state.seen.set(next, state.sessions.get(next).updated_at);
      state.selected = next;
      state.ui.details = state.ui.agents = false;
      emit("selection");
    }
  }

  function select(key) {
    if (!canSelect(key)) return;
    state.preferred = key;
    storageSet(SELECTION_KEY, key);
    if (key === state.selected) return;
    state.seen.set(key, state.sessions.get(key).updated_at);
    state.selected = key;
    state.ui.agents = false;
    emit("selection");
  }

  function selected() {
    return state.selected ? state.sessions.get(state.selected) || null : null;
  }

  function canControl(session) {
    const current = session && state.sessions.get(session.key);
    return Boolean(current && current.lifecycle === "active" && !presenceOnly(current)
      && state.connected && state.stream === "open");
  }

  function items(key) {
    return state.transcripts.get(key) || new Map();
  }

  function retainsSession(key) {
    return state.sessions.has(key) || removedSessions.has(key);
  }

  // Page actions ------------------------------------------------------

  function addPending(key, prompt) {
    // A new prompt replaces confirmed failures but keeps unresolved outcomes.
    const kept = (state.pending.get(key) || []).filter((entry) => entry.status !== "failed");
    if (kept.length >= MAX_PENDING_PROMPTS) {
      const oldest = kept.shift();
      if (oldest.status !== "sent") setUnknown(key, true);
    }
    state.pending.set(key, [...kept, prompt]);
    emit("pending", key);
  }

  function removePending(key, commandId) {
    const prompts = state.pending.get(key) || [];
    savePending(key, prompts.filter((entry) => entry.commandId !== commandId));
  }

  function savePending(key, prompts) {
    if (prompts.length) state.pending.set(key, prompts);
    else state.pending.delete(key);
    emit("pending", key);
  }

  function updatePending(key, commandId, change) {
    const prompt = (state.pending.get(key) || []).find((entry) => entry.commandId === commandId);
    if (!prompt) return;
    Object.assign(prompt, change);
    settlePending(key);
    emit("pending", key);
  }

  function shown(transcript, prompt) {
    return transcript.has(`q:${prompt.commandId}`) || [`m:${prompt.commandId}`, `m:user:${prompt.commandId}`]
      .some((id) => (transcript.get(id) || {}).role === "user");
  }

  // A prompt settles only when its correlated user message arrives (ADR 0044),
  // or when the Bridge shows it waiting in the session's queue (ADR 0059).
  function settlePending(only) {
    for (const [key, prompts] of state.pending) {
      if (only && key !== only) continue;
      const transcript = items(key);
      const left = prompts.filter((prompt) => !shown(transcript, prompt));
      if (left.length !== prompts.length) savePending(key, left);
    }
  }

  function setDeciding(approvalId, on) {
    if (on) state.deciding.add(approvalId);
    else state.deciding.delete(approvalId);
    emit("approvals");
  }

  function setActing(promptId, on) {
    if (on) state.acting.add(promptId);
    else state.acting.delete(promptId);
    emit("acting");
  }

  function setUnknown(key, on) {
    if (!retainsSession(key) || state.unknown.has(key) === on) return;
    if (on) state.unknown.add(key);
    else state.unknown.delete(key);
    emit("unknown", key);
  }

  function setCatalog(key, value) {
    state.catalogs.set(key, value);
    emit("catalog", key);
  }

  function setSearch(value) {
    state.search = value;
    emit("search");
  }

  // Without a value, flip the flag.
  function setUi(name, value) {
    const next = value === undefined ? !state.ui[name] : Boolean(value);
    if (state.ui[name] === next) return;
    state.ui[name] = next;
    // Both panels stand beside the conversation, one at a time.
    if (next && name === "details") state.ui.agents = false;
    if (next && name === "agents") state.ui.details = false;
    emit("ui");
  }

  return {
    state, on, emit, applySnapshot, applySessions, applyPatch, setStream, select, selected, canControl, items, unseen, retainsSession,
    addPending, removePending, updatePending, setDeciding, setActing, setUnknown, setCatalog, setSearch, setUi,
  };
}

// Applies one patch to a transcript's items and returns the id it changed.
export function patchItems(items, payload) {
  if (payload.op === "upsert") {
    items.set(payload.item.id, payload.item);
    return payload.item.id;
  }
  const item = items.get(payload.id);
  if (payload.op === "remove") items.delete(payload.id);
  else if (payload.op === "append" && item && typeof item[payload.field] === "string") {
    const kept = payload.trim ? item[payload.field].slice(payload.trim) : item[payload.field];
    item[payload.field] = kept + payload.text;
  }
  return payload.id;
}

function storageGet(key) {
  try {
    return window.localStorage.getItem(key);
  } catch (error) {
    return null;
  }
}

function storageSet(key, value) {
  try {
    window.localStorage.setItem(key, value);
  } catch (error) {
    // Private windows may refuse storage; the selection then lasts one page.
  }
}

export { storageGet, storageSet };
