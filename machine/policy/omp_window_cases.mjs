// Stub-server cases for omp_window_hook.js, one per argv[0].
//
// Driven by test_omp_window_hook.py, which owns the assertions; this file
// stands a fake context up on 127.0.0.1:0, fires the hook's events at a
// fake `pi`, and prints {"calls": [...], "hits": [...], "threw": bool} as JSON.

import hook from "./omp_window_hook.js";

const name = process.argv[2];
const hits = [];
const calls = [];

const server = Bun.serve({
  port: 0,
  hostname: "127.0.0.1",
  fetch(request) {
    const url = new URL(request.url);
    hits.push({ path: url.pathname, model: url.searchParams.get("model"), auth: request.headers.get("authorization") });
    if (name === "unauthorized") return Response.json({ window: 131072 }, { status: 401 });
    if (name === "garbage") return new Response("not json");
    if (name === "bad_window") return Response.json({ window: "big" });
    if (name === "configured") return Response.json({ window: 16384, source: "configured" });
    return Response.json({ window: name === "same" ? 32768 : 131072 });
  },
});
const base = `http://127.0.0.1:${server.port}/v1`;
if (name === "server_down") server.stop(true);

const entry = (id, extra = {}) => ({
  provider: "hai", id, name: id, api: "openai-completions", baseUrl: base, reasoning: true,
  input: ["text"], cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 },
  contextWindow: 32768, maxTokens: 8192, compat: { thinkingFormat: "qwen-chat-template" }, ...extra,
});
const models = [entry("hai-local"), entry("any-local"), entry("any-shared", { contextWindow: 65536 })];
if (name === "other_provider") models.forEach((m) => { m.provider = "openai"; });

const registry = {
  getAll: () => models,
  // The provider's own `headers` (omp-door-models.yml), kept on the provider, never on a model.
  getProviderHeaders: async (provider) => (provider === "hai"
    ? { "x-pronis-priority": "background", "x-pronis-kind": "code" } : undefined),
  find: (provider, id) => {
    const m = models.find((x) => x.provider === provider && x.id === id);
    return m && { ...m, fresh: true };
  },
};
const handlers = {};
const pi = {
  on: (event, fn) => { handlers[event] = fn; },
  registerProvider: (provider, config) => calls.push({ fn: "registerProvider", provider, config }),
  setModel: async (model) => { calls.push({ fn: "setModel", model }); return true; },
};
if (name === "no_token") delete process.env.PRONIS_TOKEN; else process.env.PRONIS_TOKEN = "tok";

hook(pi);
const ctx = { model: models[1], modelRegistry: registry };
let threw = false;
try {
  await handlers.session_start({}, ctx);
  if (name === "two_events") await handlers.before_agent_start({}, ctx);
} catch { threw = true; }
server.stop(true);
console.log(JSON.stringify({ calls, hits, threw }));
