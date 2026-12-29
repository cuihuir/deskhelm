// The page's only network code: one event stream and JSON requests.

import { LANGUAGE, LANGUAGE_HEADER } from "./i18n.js";
import { setWords } from "./text.js";

export function openStream(store) {
  let source = null;
  let delay = 1000;
  let leaving = false;
  window.addEventListener("pagehide", () => {
    leaving = true;
    source.close();
    store.setStream("lost");
  });
  // A page restored from the back/forward cache needs its stream again.
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) {
      leaving = false;
      start();
    }
  });
  store.on("gap", () => {
    store.setStream("lost");
    source.close();
    start();
  });

  const read = (handler) => (event) => {
    let payload = null;
    try {
      payload = JSON.parse(event.data);
    } catch (error) {
      return;
    }
    if (payload && typeof payload === "object") handler(payload);
  };

  function start() {
    const opened = new EventSource(`/api/events?lang=${LANGUAGE}`);
    source = opened;
    const active = () => !leaving && opened === source;
    opened.addEventListener("snapshot", read((payload) => {
      if (!active()) return;
      delay = 1000;
      setWords(payload.words);
      if (store.applySnapshot(payload)) store.setStream("open");
    }));
    opened.addEventListener("sessions", read((payload) => {
      if (active()) store.applySessions(payload);
    }));
    opened.addEventListener("patch", read((payload) => {
      if (active()) store.applyPatch(payload);
    }));
    opened.addEventListener("error", () => {
      if (!active()) return;
      store.setStream("lost");
      // EventSource retries a dropped stream itself, but not a refused one.
      if (opened.readyState === EventSource.CLOSED) refused(active);
    });
  }

  async function refused(active) {
    try {
      const response = await fetch("/api/ping", { cache: "no-store", headers: LANGUAGE_HEADER });
      if (response.status === 401 && active()) {
        store.setStream("signed_out");
        return;
      }
    } catch (error) {
      // The web process is gone; keep trying.
    }
    setTimeout(() => { if (active()) start(); }, delay);
    delay = Math.min(delay * 2, 30000);
  }

  start();
}

// One subagent's transcript: a snapshot, then patches with revisions of their
// own. A skipped revision or a dropped stream starts again from a snapshot.
export function openAgentStream(key, agent, handlers) {
  const url = "/api/agent/events?" + new URLSearchParams({ key, agent, lang: LANGUAGE });
  let source = null;
  let timer = 0;
  let rev = -1;
  const again = () => {
    source.close();
    handlers.lost();
    clearTimeout(timer);
    timer = setTimeout(start, 2000);
  };
  function start() {
    const opened = new EventSource(url);
    source = opened;
    rev = -1;
    opened.addEventListener("snapshot", (event) => {
      if (opened !== source) return;
      const payload = JSON.parse(event.data);
      rev = payload.rev;
      handlers.snapshot(payload.items);
    });
    opened.addEventListener("patch", (event) => {
      if (opened !== source || rev < 0) return;
      const payload = JSON.parse(event.data);
      if (payload.rev <= rev) return;
      if (payload.rev !== rev + 1) {
        again();
        return;
      }
      rev = payload.rev;
      handlers.patch(payload);
    });
    opened.addEventListener("error", () => {
      if (opened === source) again();
    });
  }
  start();
  return {
    close() {
      clearTimeout(timer);
      source.close();
      source = null;
    },
  };
}

export function sessionFields(session) {
  return { agent_id: session.agent_id, session_id: session.session_id, project_id: session.project_id };
}

export async function control(body) {
  try {
    const response = await fetch("/api/control", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...LANGUAGE_HEADER },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(body.attachment ? 65000 : 15000),
    });
    const payload = await response.json();
    if (payload && (response.ok ? payload.command_id === body.command_id && typeof payload.code === "string"
                               : typeof payload.error === "string")) {
      return { ok: response.ok, payload };
    }
  } catch (error) {
    // A connection, timeout, or invalid reply can all lose the receipt.
  }
  // The server may have acted before the response was lost.
  return { ok: false, payload: { error: "request_lost" } };
}

export async function catalog(session) {
  const query = new URLSearchParams(sessionFields(session));
  try {
    const response = await fetch(`/api/catalog?${query}`, { cache: "no-store", headers: LANGUAGE_HEADER });
    const payload = await response.json().catch(() => ({}));
    return { ok: response.ok, payload };
  } catch (error) {
    return { ok: false, payload: { error: "request_lost" } };
  }
}

// A launch is written once. If its reply is lost only the receipt is read.
async function launchRequest(path, body = null) {
  try {
    const response = await fetch(path, {
      cache: "no-store",
      signal: AbortSignal.timeout(8000),
      headers: LANGUAGE_HEADER,
      ...(body ? { method: "POST", headers: { "Content-Type": "application/json", ...LANGUAGE_HEADER }, body: JSON.stringify(body) } : {}),
    });
    if (response.status === 401) return { error: "unauthorized" };
    const result = await response.json();
    if (response.ok || typeof result.error === "string") return result;
  } catch (error) {
    // The host might have started even if this request timed out.
  }
  return { error: "request_lost" };
}

export function launchCatalog(epoch, directory, page) {
  const query = directory ? "?" + new URLSearchParams({ epoch, directory, page }) : "";
  return launchRequest("/api/launch/catalog" + query);
}

export async function launchSession(command) {
  const { epoch, command_id } = command;
  const path = "/api/launch?" + new URLSearchParams({ epoch, command_id });
  const deadline = Date.now() + 55000;
  let result = await launchRequest("/api/launch", command);
  if (result.error && result.error !== "request_lost") return result;
  while (Date.now() < deadline) {
    if (result.command_id === command_id && ["opened", "failed", "unknown"].includes(result.status)) return result;
    if (result.error && !["request_lost", "launch_not_found"].includes(result.error)) break;
    await new Promise((resolve) => setTimeout(resolve, 750));
    result = await launchRequest(path);
  }
  return { status: "unknown" };
}
