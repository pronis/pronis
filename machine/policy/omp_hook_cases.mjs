// Stub-server cases for omp_hook.js's decision function, one per argv[0].
//
// Driven by test_omp_hook.py, which owns the assertions; this file only stands
// a fake gate up, calls decide() against it, and prints what happened as JSON:
//   {"result": <what decide returned>, "hits": ["POST /v1/policy/decide", ...]}
// Nothing here reaches the real gateway: every case serves on 127.0.0.1:0.

import { decide } from "./omp_hook.js";

const TIMEOUT_MS = 300; // GATE_TIMEOUT_MS, shrunk so a hung gate is testable
const WAIT_MS = 1_000; // APPROVAL_WAIT_MS, shrunk so an unanswered ask is too
const POLL_MS = 25; // APPROVAL_POLL_MS, shrunk so several polls fit in that wait

const event = { toolName: "bash", input: { command: "rm -rf /etc" } };
const hits = [];
/** The `context` each decide carried; null when the hook sent none. */
const contexts = [];
const terminals = [];
/** The `agent` each decide named. */
const agents = [];

// The notifier's seam. An unattended run has no dialog, so the parked row is
// announced with `notify-send`; recording the argv instead of spawning keeps
// this suite from putting a toast on the real desktop.
const notified = [];
const spawn = (command, args) => {
  notified.push([command, ...args]);
  return { unref() {} };
};
// The surface's seam: refuses, so the notify-send fallback above is what the
// cases see — except the one case where the live-surface path is the subject.
const surfaced = [];
const surface = async (_env, message) => {
  surfaced.push(message);
  return name === "ask_unattended_reaches_surface";
};

/** The owner's hand on a parked row: `armed` while this case is the late-answer
 *  one, and `state` is what he answered, set between the two decides. */
const answeredLate = { armed: false, state: "pending" };

/** A gate that answers `decide` with `verdict` and each poll with the next
 *  entry of `states` (the last one repeating), optionally breaking the
 *  write-back. */
function serve({ verdict, states = [], resolveStatus = 200, body, delayMs = 0, payload = {}, closed = "expired" }) {
  return Bun.serve({
    port: 0,
    hostname: "127.0.0.1",
    async fetch(request) {
      const path = new URL(request.url).pathname;
      hits.push(`${request.method} ${path}`);
      if (delayMs) await new Promise((r) => setTimeout(r, delayMs));
      if (body !== undefined) return new Response(body, { headers: { "content-type": "application/json" } });
      if (path === "/v1/policy/decide") {
        const asked = await request.json();
        contexts.push(asked.context ?? null);
        terminals.push(asked.terminal ?? null);
        agents.push(asked.agent ?? null);
        return Response.json(verdict);
      }
      if (path.endsWith("/withdraw")) {
        return new Response(JSON.stringify({ action_id: "a1", status: closed }), { status: resolveStatus, headers: { "content-type": "application/json" } });
      }
      if (answeredLate.armed) {
        // A row the owner answers on his own clock, not on the agent's: pending
        // for the first call's whole wait, answered before the retry polls it.
        return Response.json({ action_id: "a1", status: answeredLate.state, payload });
      }
      const state = states.length > 1 ? states.shift() : (states[0] ?? "pending");
      return Response.json({ action_id: "a1", status: state, payload });
    },
  });
}

const parked = {
  decision: "ask",
  class: "destructive",
  reason: "deletes outside the workspace",
  approval: { action_id: "a1", poll: "/v1/approvals/a1" },
};

const never = { confirm: () => new Promise(() => {}) };
const answers = (value) => ({ confirm: async () => value });

const cases = {
  allow: () => [serve({ verdict: { decision: "allow", class: "read", reason: "read only" } }), null],
  deny: () => [serve({ verdict: { decision: "deny", class: "destructive", reason: "outside the workspace" } }), null],
  ask_approved_in_cockpit: () => [serve({ verdict: parked, states: ["pending", "approved"] }), never],
  ask_denied_in_cockpit: () => [serve({ verdict: parked, states: ["pending", "denied"] }), never],
  ask_denied_with_a_message: () => [serve({ verdict: parked, states: ["pending", "denied"], payload: { message: "use mkdir instead" } }), never],
  ask_approved_in_terminal: () => [serve({ verdict: parked, states: ["pending"] }), answers(true)],
  ask_approved_in_terminal_after_a_cockpit_denial: () => [
    serve({ verdict: parked, states: ["pending"], closed: "denied" }), answers(true)],
  ask_denied_in_terminal: () => [serve({ verdict: parked, states: ["pending"] }), answers(false)],
  ask_writeback_fails: () => [serve({ verdict: parked, states: ["pending"], resolveStatus: 500 }), answers(true)],
  ask_nobody_answers: () => [serve({ verdict: parked, states: ["pending"] }), never],
  // Unattended (`omp -p`): omp passes no ui, so the row is announced instead.
  ask_unattended_notifies: () => [serve({ verdict: parked, states: ["pending", "approved"] }), null],
  ask_unattended_reaches_surface: () => [serve({ verdict: parked, states: ["pending", "approved"] }), null],
  // Two decides in one process, the way a blocked model retries the same call.
  // The row is answered between them, so the retry must resume it rather than
  // park a second one — that resume is the whole reason the wait can be shorter
  // than omp's 30s handler ceiling.
  retry_resumes_an_answered_row: () => {
    answeredLate.armed = true;
    return [serve({ verdict: parked }), null];
  },
  retry_while_still_pending: () => [serve({ verdict: parked, states: ["pending"] }), null],
  malformed: () => [serve({ body: "<html>not the gate</html>" }), null],
  not_a_decision: () => [serve({ verdict: { decision: "maybe" } }), null],
  // Every request takes 270ms, well inside its own timeout, the budget is 700ms and the
  // wait 1000ms: uncapped, the post, the polls and the last poll overrun it.
  ask_slow_gate_within_budget: () => [serve({ verdict: parked, states: ["pending"], delayMs: TIMEOUT_MS * 0.9 }), null],
  retry_slow_gate_keeps_the_row: () => [serve({ verdict: parked, states: ["pending"], delayMs: TIMEOUT_MS * 0.9 }), null],
  timeout: () => [serve({ verdict: { decision: "allow" }, delayMs: TIMEOUT_MS * 4 }), null],
};

const name = process.argv[2];
let server = null;
let ui = null;
let env = { PRONIS_POLICY_URL: "", PRONIS_TOKEN: "t0ken" };

if (name === "server_down") {
  // A port nothing is listening on: bound, read for its number, then closed.
  const probe = Bun.serve({ port: 0, hostname: "127.0.0.1", fetch: () => new Response("") });
  env.PRONIS_POLICY_URL = `http://127.0.0.1:${probe.port}`;
  probe.stop(true);
} else if (name === "gate_back_after_restart") {
  // A gate being restarted: behind a proxy it first resets each connection, then
  // nothing listens, then it answers again on the same port.
  const probe = Bun.serve({ port: 0, hostname: "127.0.0.1", fetch: () => new Response("") });
  const port = probe.port;
  probe.stop(true);
  const { createServer } = await import("node:net");
  const resetting = createServer((socket) => socket.destroy());
  await new Promise((r) => resetting.listen(port, "127.0.0.1", r));
  env.PRONIS_POLICY_URL = `http://127.0.0.1:${port}`;
  setTimeout(() => resetting.close(), 200);
  setTimeout(() => {
    server = Bun.serve({ port, hostname: "127.0.0.1", fetch: (request) => {
      hits.push(`${request.method} ${new URL(request.url).pathname}`);
      return Response.json({ decision: "allow", class: "read", reason: "read only" });
    } });
  }, 400);
} else if (name === "no_base_url") {
  delete env.PRONIS_POLICY_URL;
} else if (name === "sandboxed_context") {
  [server, ui] = cases.allow();
  env.PRONIS_POLICY_URL = `http://127.0.0.1:${server.port}`;
  env.PRONIS_POLICY_CONTEXT = "sandboxed";
} else if (name === "named_agent") {
  [server, ui] = cases.allow();
  env.PRONIS_POLICY_URL = `http://127.0.0.1:${server.port}`;
  env.PRONIS_POLICY_AGENT = "omp-cloud";
} else if (name === "no_token") {
  env = { PRONIS_POLICY_URL: "http://127.0.0.1:1" };
} else {
  const build = cases[name];
  if (!build) throw new Error(`unknown case ${name}`);
  [server, ui] = build();
  env.PRONIS_POLICY_URL = `http://127.0.0.1:${server.port}`;
}

// test_pane_state.py hands a throwaway tmux pane under names of its own, so a
// suite run from inside a real cockpit terminal never marks that terminal.
if (process.env.PRONIS_TEST_TMUX_PANE) {
  Object.assign(env, {
    TMUX: process.env.PRONIS_TEST_TMUX,
    TMUX_PANE: process.env.PRONIS_TEST_TMUX_PANE,
    PATH: process.env.PATH,
  });
}

const BUDGET_MS = 700; // HANDLER_BUDGET_MS, shrunk so the last poll straddles it
const opts = { env, ui, spawn, surface, timeoutMs: TIMEOUT_MS, waitMs: WAIT_MS, pollMs: POLL_MS };
if (name.includes("slow_gate") || name === "server_down") opts.budgetMs = BUDGET_MS;
// The budget is what must cut these, never the per-call timeout: 30ms between it and the gate's answer failed on a busy box.
if (name.includes("slow_gate")) opts.timeoutMs = TIMEOUT_MS * 2;
const t0 = Date.now();
const result = await decide(event, opts);
const elapsedMs = Date.now() - t0;
// A `retry_` case is the same call coming back after its block, in the same
// process — which is the only place `pendingApprovals` lives.
// Between the block and the retry is where the owner gets to the cockpit.
if (answeredLate.armed) answeredLate.state = "approved";
const retry = name.startsWith("retry_") ? ((await decide(event, opts)) ?? null) : undefined;
server?.stop(true);
console.log(JSON.stringify({ elapsedMs, budgetMs: BUDGET_MS, result: result ?? null, retry, hits, notified, surfaced, contexts, terminals, agents }));
// A gate that comes back after decide gave up would keep the process alive.
process.exit(0);
