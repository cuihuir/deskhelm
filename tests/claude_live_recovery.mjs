// Synthetic Claude mod API. A failed selection, heartbeat challenge and
// expired active lease must not require a prompt or a new native process.
import assert from "node:assert/strict";
import { setImmediate } from "node:timers/promises";
import { register } from "../adapters/claude/deskhelm_claude_adapter/live_mod/hooks/register.js";

const hooks = new Map();
register((name, ...args) => {
  hooks.set(name, args.at(-1));
  return { catch() {} };
});
let tick;
let challenge = false;
let expire = false;
const requests = [];
const api = {
  config: { list: () => [] }, command: { list: () => [] },
  env: { get: name => name.endsWith("_SOCKET") ? "/fixture" : "fixture" },
  clock: { every: (_, callback) => { tick = callback; return { cancel() {} }; } },
  session: { id: () => "fixture", cwd: () => "/workspace", surfaces: () => ["terminal"],
    model: () => "claude-opus-5-5",
    usage: () => ({ context: { percent: 25 }, rateLimits: [{ kind: "seven_day", percentUsed: 11 }] }) },
  http: { fetch: async (url, options) => {
    const body = JSON.parse(options.body);
    requests.push({ path: new URL(url).pathname, ...body });
    if (requests.length === 1) throw new Error("transport unavailable");
    if (url.endsWith("/poll") && expire) {
      expire = false;
      return { status: 409 };
    }
    const verify = challenge;
    challenge = false;
    return { ok: true, text: JSON.stringify({ verify }) };
  } },
};
const hook = (name, data) => hooks.get(name)(api, data, event => event);
const advance = async () => { tick(); await setImmediate(); };
hook("session.start", { isInteractive: true, surface: "terminal" });
await setImmediate();
assert.equal(requests.length, 1);
await advance();
assert.equal(requests.length, 1);
await advance();
assert.equal(requests.at(-1).path, "/poll");
hook("turn.start", { turnId: "active" });
await setImmediate();
challenge = true;
await advance();
await advance();
assert.equal(requests.at(-1).terminal, true);
assert.equal(requests.at(-1).cwd, "/workspace");
assert.equal(requests.at(-1).selection, 2);
expire = true;
await advance();
await advance();
await advance();
const selections = requests.filter(r => r.type === "select");
assert.deepEqual(selections.map(r => r.selection), [1, 2, 3]);
assert.equal(selections.at(-1).turn_id, "active");
assert.equal(requests.at(-1).busy, true);
hook("turn.complete", { turnId: "active", reason: "answer", answer: "Done" });
await setImmediate();
assert.equal(requests.at(-1).type, "turn_complete");
hook("session.measure", {});
await setImmediate();
const usage = requests.at(-1);
assert.equal(usage.type, "usage");
assert.deepEqual(usage.limits, [{ kind: "seven_day", percentUsed: 11 }]);
assert.equal(usage.model, "claude-opus-5-5");
hook("session.end", { sessionId: "fixture" });
await setImmediate();
await advance();
assert.equal(requests.at(-1).type, "end");
