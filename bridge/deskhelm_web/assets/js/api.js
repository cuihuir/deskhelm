// The page's only network code: one event stream and two JSON requests.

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
    const opened = new EventSource("/api/events");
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
      const response = await fetch("/api/ping", { cache: "no-store" });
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

export function sessionFields(session) {
  return { agent_id: session.agent_id, session_id: session.session_id, project_id: session.project_id };
}

export async function control(body) {
  try {
    const response = await fetch("/api/control", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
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
    const response = await fetch(`/api/catalog?${query}`, { cache: "no-store" });
    const payload = await response.json().catch(() => ({}));
    return { ok: response.ok, payload };
  } catch (error) {
    return { ok: false, payload: { error: "request_lost" } };
  }
}
