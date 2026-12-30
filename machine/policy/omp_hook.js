/**
 * The permission gate, in front of a coding agent's tool calls.
 *
 * `terminals.toml`'s `omp-door` runs omp against a profile whose only model
 * provider is context, so every *token* that launcher spends is metered and
 * logged. Its *tool calls* were not: the agent could write a file or run a
 * command without the composition ever seeing it. This hook closes that, and it
 * has to do so without taking the terminal away — the whole reason the launcher
 * exists is that a coding agent you cannot type at is not a coding agent. So the
 * gate is an `omp --hook`, not a wrapper around omp: the TUI stays exactly as it
 * was, and one dialog appears in it when the engine parks a row.
 *
 * On every `tool_call` — which omp fires at arg-prep time, before its own
 * approval gate — the tool and its arguments go to the engine:
 *
 *     POST <PRONIS_POLICY_URL>/v1/policy/decide
 *       {"tool": ..., "input": {...}, "agent": "omp-door"}
 *     -> {"decision": "allow"|"deny"|"ask", "class": ..., "reason": ...,
 *         "approval": {"action_id": ..., "poll": "/v1/approvals/<id>"}}
 *
 * `allow` returns nothing and the call goes on to omp's own gate; `deny` blocks
 * with the engine's reason, which omp hands back to the model as a tool error.
 *
 * `ask` means the engine has already parked the row, so there are two places the
 * owner can answer from — the cockpit's approvals list and the terminal he is
 * sitting in — and both must reach the same store. This races the poll against
 * `ctx.ui.confirm`; whichever answers first wins. A terminal answer withdraws
 * the row (`/withdraw`) rather than approving it: the engine refuses an answer
 * from the principal that raised the row, since the agent can read that token
 * off its own environment. If the withdraw fails the call is blocked: an answer
 * the store never closed is not an answer.
 *
 * **Fail closed, everywhere.** No base URL, no token, gate unreachable, an answer
 * that will not parse, an `ask` nobody resolves inside `APPROVAL_WAIT_MS` — all
 * of them block. A wedged or absent gate must never read as an allow, because
 * the failure mode of the other choice is an ungoverned agent that looks
 * governed.
 *
 * Environment (both inherited from the gateway's own service; neither is ever
 * written to a file or a command line):
 *   PRONIS_POLICY_URL  base URL of the engine exposing /v1/policy and /v1/approvals
 *   PRONIS_TOKEN       the agents' own bearer token (principal `omp`), handed to
 *                   the child by `terminals.toml`'s `token_env`
 *   PRONIS_POLICY_AGENT  optional; the launcher named on the approval card.
 *                   Unset is `omp-door`; omp-cloud carries the same gate.
 *   PRONIS_POLICY_CONTEXT  optional; the engine context the call is judged in.
 *                   Unset is `autonomous`. The coder lane sets `sandboxed` for a
 *                   run it confined under bwrap, which meets its own bar.
 *   PRONIS_TESTS_AFTER_EDIT  optional; seconds of tests to run after each edit
 *                   (`tests_after_edit.js`). Only the coder lane sets it.
 */

import { spawn } from "node:child_process";
import { readFileSync } from "node:fs";
import { markPane, paneName } from "./pane_state.js";
import { testsAfterEdit } from "./tests_after_edit.js";

/** The system's display name, from the `NAME` file: two levels up in the repo,
 *  one level up where the coder lane mounts this directory (`/opt/policy`) and
 *  the file beside it. Unreadable, the gate still speaks, just unnamed. */
const NAME = (() => {
  for (const rel of ["../../NAME", "../NAME"]) {
    try {
      return readFileSync(new URL(rel, import.meta.url), "utf8").trim();
    } catch {
      /* try the next place */
    }
  }
  return "the system";
})();

/** The agent name the engine's policy sees; matches the terminals.toml key. */
const agentName = (env) => env.PRONIS_POLICY_AGENT || "omp-door";

/** One HTTP call to the gate. Past this the gate counts as unreachable. */
export const GATE_TIMEOUT_MS = 5_000;

/** Connection errors a restarting gate gives (directly, or reset by the socket proxy
 *  in front of it); the decide is retried on these until the handler budget runs out. */
const GATE_RESTARTING = new Set(["ECONNREFUSED", "ECONNRESET"]);

/** The pause between those retries. */
const GATE_RETRY_MS = 250;

/** How often a parked row is re-read while waiting for an answer. */
export const APPROVAL_POLL_MS = 1_000;

/** How long an `ask` may stay unanswered before this call becomes a block.
 *
 *  It has to fit inside omp's own ceiling, not the owner's patience: omp gives
 *  a `tool_call` handler 30 seconds (`handlerTimeoutForEvent` →
 *  `#runHandlerWithTimeout`), logs `Extension handler timed out`, and then runs
 *  the tool as if no hook had objected. A hook that waits longer than that does
 *  not fail closed, it fails *open* — measured 2026-09-18, when thirteen parked
 *  rows were bypassed this way while the owner was still reading the
 *  notification (DECISIONS.md D.40).
 *
 *  Waiting less than the owner needs is not a refusal to wait: the row stays
 *  open at the engine, this call blocks, and the model's retry resumes the same
 *  row through `pendingApprovals` — so an answer that arrives in a minute still
 *  lands, on the retry rather than on this call. */
export const APPROVAL_WAIT_MS = 20 * 1_000;

/** Everything one handler invocation may spend, from entry to its return.
 *
 *  omp abandons a `tool_call` handler at 30 s and then runs the tool, so the
 *  whole handler — resume GET, decide POST, the pane spawns, the wait and the
 *  last poll — has to answer before that, not just the wait. This is that 30 s
 *  less a margin for the one thing it cannot cap: the closing `markPane`
 *  spawnSync (2 s) after the wait. Past it the call blocks with the row left
 *  open, exactly like an unanswered wait. */
export const HANDLER_BUDGET_MS = 25 * 1_000;

/** The row a given call is already parked behind, keyed by the call itself.
 *
 *  Without this, every retry of a blocked call POSTs `/v1/policy/decide` again
 *  and parks a *new* row, so the owner's answer to the first one is answered
 *  into the void and the agent can never get past a gated call. Keyed by tool
 *  and arguments, and the entry is dropped the moment the row resolves, so this
 *  resumes one question — it never becomes standing permission for a tool.
 *
 *  Exported so a test can clear it between cases in one process. */
export const pendingApprovals = new Map();

/** The key a call is remembered by: the same tool with the same arguments is
 *  the same question. `JSON.stringify` over sorted keys so argument order in
 *  the model's output does not mint a second row for one question. */
export function approvalKey(event) {
  const input = event.input ?? {};
  const sorted = Object.keys(input)
    .sort()
    .map((k) => [k, input[k]]);
  return JSON.stringify([event.toolName, sorted]);
}

const APPROVED = new Set(["approved", "approve", "allow", "allowed"]);
const DENIED = new Set(["denied", "deny", "rejected", "blocked"]);
const PENDING = new Set(["pending", "parked", "waiting", "open"]);

const block = (reason) => ({ block: true, reason: `${NAME} gate: ${reason}` });

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/**
 * Tell the owner a row is waiting on him, when there is no terminal to tell him
 * in. An unattended run (`omp -p`) has `ctx.hasUI === false`, so the dialog half
 * of the race never appears and the only other place the row shows is the
 * cockpit's approvals list — which nobody is looking at either. Without this the
 * run sits for `APPROVAL_WAIT_MS` and then fails closed, and the first the owner
 * hears of it is a dead run.
 *
 * The notice goes to surface's socket as a `notify` message, the same door
 * `machine/notify.py` uses, which relays it to the avatar's toast and the
 * cockpit's activity row at once. `notify-send` is only the fallback for a
 * surface that is down: on Omarchy the shell owns the desktop's notification
 * name, and a `notify-send` there showed every notice twice (2026-09-25).
 *
 * Fire and forget, and never allowed to affect the gate: a box with no surface,
 * no `notify-send`, or a notification daemon that refuses is a box that does
 * not get told, not a call that gets blocked.
 */
function notifyParked(event, reason, spawnImpl, surfaceImpl, env) {
  const summary = `Approval waiting — ${event.toolName}`;
  const body = `${reason}\n\n${summarise(event.input)}`;
  const message = { type: "notify", summary, body, urgency: 2, app_name: "pronis" };
  Promise.resolve()
    .then(() => surfaceImpl(env, message))
    .catch(() => false)
    .then((reached) => {
      if (reached) return;
      try {
        spawnImpl("notify-send", ["--app-name=pronis", "--urgency=critical", summary, body],
          { stdio: "ignore", detached: true }).unref();
      } catch {
        // No notifier on this box. The row is still parked and still answerable
        // from the cockpit; the gate's behaviour is unchanged either way.
      }
    });
}

/**
 * One `notify` message on surface's socket; resolves whether it was taken.
 * The token rides the first message, which the surface accepts in place of a
 * header, and an accepted caller is sent the snapshot first — a refused one is
 * closed instead, so the first frame is the proof the notice will land.
 */
export function toSurface(env, message, timeoutMs = GATE_TIMEOUT_MS) {
  return new Promise((resolve) => {
    let ws = null;
    const done = (reached) => {
      clearTimeout(timer);
      try { ws?.close(); } catch { /* already closed */ }
      resolve(reached);
    };
    const timer = setTimeout(() => done(false), timeoutMs);
    try {
      ws = new WebSocket(String(env.PRONIS_SURFACE_URL ?? "ws://127.0.0.1:18700"));
    } catch {
      done(false);
      return;
    }
    ws.onopen = () => ws.send(JSON.stringify({ type: "auth", token: String(env.PRONIS_TOKEN ?? "") }));
    ws.onmessage = () => {
      ws.send(JSON.stringify(message));
      done(true);
    };
    ws.onerror = () => done(false);
    ws.onclose = () => done(false);
  });
}

async function callJson(fetchImpl, url, token, init, timeoutMs) {
  const response = await fetchImpl(url, {
    ...init,
    headers: {
      "content-type": "application/json",
      authorization: `Bearer ${token}`,
      ...(init.headers || {}),
    },
    signal: AbortSignal.timeout(timeoutMs),
  });
  if (!response.ok) throw new Error(`${url} answered ${response.status}`);
  const body = await response.json();
  if (body === null || typeof body !== "object") throw new Error(`${url} answered a ${typeof body}, not an object`);
  return body;
}

/** A parked row's state, as one of true (approved) / false (denied) / null
 *  (still pending, or an answer this cannot read). */
function readState(row) {
  const raw = row.decision ?? row.status ?? row.state ?? row.resolution;
  if (typeof raw !== "string") return null;
  const word = raw.toLowerCase();
  if (APPROVED.has(word)) return true;
  if (DENIED.has(word)) return false;
  if (PENDING.has(word)) return null;
  // An unrecognised terminal word is not a pending row and not an approval.
  return false;
}

/** What the owner sees when a row is parked: enough to judge the call without
 *  leaving the terminal, and short enough to fit a dialog. */
function summarise(input) {
  const text = JSON.stringify(input ?? {});
  return text.length > 400 ? `${text.slice(0, 400)}…` : text;
}

/**
 * The whole decision for one tool call. Exported so it can be driven against a
 * stub server without omp in the loop.
 *
 * @param event {{toolName: string, input: Record<string, unknown>}}
 * @param opts  {{env?: object, fetch?: function, ui?: {confirm(t,m): Promise<boolean>}|null,
 *               timeoutMs?: number, waitMs?: number, pollMs?: number, spawn?: function}}
 *              `ui` null means an unattended run: the parked row is announced
 *              with a desktop notification instead of a dialog. `spawn` is that
 *              notifier's seam, so a test never starts a process.
 * @returns undefined to let the call through, or `{block, reason}`.
 */
export async function decide(event, opts = {}) {
  const env = opts.env ?? process.env;
  const fetchImpl = opts.fetch ?? fetch;
  const ui = opts.ui ?? null;
  const timeoutMs = opts.timeoutMs ?? GATE_TIMEOUT_MS;
  const waitMs = opts.waitMs ?? APPROVAL_WAIT_MS;
  const pollMs = opts.pollMs ?? APPROVAL_POLL_MS;
  const end = Date.now() + (opts.budgetMs ?? HANDLER_BUDGET_MS);
  const base = String(env.PRONIS_POLICY_URL ?? "").replace(/\/+$/, "");
  const token = String(env.PRONIS_TOKEN ?? "");
  if (!base) return block("PRONIS_POLICY_URL is unset, so there is no gate to ask.");
  if (!token) return block("PRONIS_TOKEN is unset, so the gate cannot be authenticated to.");

  // Each call gets the smaller of its own timeout and what the budget has left,
  // so no single call can run the handler past omp's ceiling.
  const call = (url, init) => {
    const left = end - Date.now();
    if (left <= 0) throw new Error("the handler's time budget ran out");
    return callJson(fetchImpl, url, token, init, Math.min(timeoutMs, left));
  };

  // A retry of a call this process already parked resumes that row rather than
  // asking for a second one. Anything other than a plain "still pending" —
  // an answer, or a gate that will not say — falls through to a fresh decide,
  // because a stale id is not a reason to stop asking the gate.
  const key = approvalKey(event);
  const resumed = pendingApprovals.get(key);
  if (resumed) {
    try {
      const row = await call(resumed.pollUrl, { method: "GET" });
      const state = readState(row);
      if (state !== null) {
        pendingApprovals.delete(key);
        if (state === true) return undefined;
        const said = typeof row.payload?.message === "string" ? row.payload.message : "";
        return block(
          said
            ? `the owner denied this call and said: ${said}`
            : `the approval for this call was denied (${resumed.reason}).`,
        );
      }
      return block(
        `this call is still parked and unanswered (${resumed.reason}). It stays open as` +
          ` ${resumed.id}; answer it in the cockpit and run the call again.`,
      );
    } catch {
      // Out of budget is not a stale id: the row is still open for the retry.
      if (end - Date.now() <= 0) return block(`this call is still parked (${resumed.reason}); the gate was too slow to answer in time. It stays open as ${resumed.id}; run the call again.`);
      pendingApprovals.delete(key);
    }
  }

  let verdict;
  for (;;) {
    try {
      verdict = await call(`${base}/v1/policy/decide`, {
        method: "POST",
        body: JSON.stringify({
          tool: event.toolName, input: event.input ?? {}, agent: agentName(env),
          context: env.PRONIS_POLICY_CONTEXT || undefined, terminal: paneName(env) || undefined,
        }),
      });
      break;
    } catch (err) {
      // A gate being restarted refuses or resets connections for a minute or so; failing
      // each call at once let an unattended run's monitor count five in a row as a stuck agent.
      if (!GATE_RESTARTING.has(err?.code) || end - Date.now() <= GATE_RETRY_MS) {
        return block(`could not be reached (${err.message ?? err}), so nothing approved this call.`);
      }
      await new Promise((r) => setTimeout(r, GATE_RETRY_MS));
    }
  }

  const decision = verdict.decision;
  const reason = typeof verdict.reason === "string" && verdict.reason ? verdict.reason : `answered ${JSON.stringify(decision)}`;
  if (decision === "allow") return undefined;
  if (decision === "deny") return block(reason);
  if (decision !== "ask") return block(`answered ${JSON.stringify(decision)}, which is not a decision this understands.`);

  const approval = verdict.approval ?? {};
  const id = approval.action_id;
  if (typeof id !== "string" || !id) return block("parked this call but named no action_id, so it cannot be resolved.");
  const pollUrl = new URL(typeof approval.poll === "string" && approval.poll ? approval.poll : `/v1/approvals/${encodeURIComponent(id)}`, `${base}/`).toString();

  // Nobody is sitting in front of this one, so the parked row has to come and
  // find him. Attended runs already show the dialog and must not also toast.
  if (!ui) notifyParked(event, reason, opts.spawn ?? spawn, opts.surface ?? toSurface, env);

  // omp's own approval events never see a row parked here, so this hook is
  // the one that shows the tab as waiting on the owner (omp_state_hook.js).
  markPane("waiting", env);
  // Remembered before the wait, not after it: omp may abandon this handler
  // mid-wait, and the row it left open is exactly what the retry has to find.
  pendingApprovals.set(key, { id, pollUrl, reason });
  const answered = await race(call, base, id, pollUrl, ui, event, reason, waitMs, pollMs, end, agentName(env));
  markPane("working", env);
  if (answered === true || answered === false) pendingApprovals.delete(key);
  return answered === true ? undefined : block(answered === false ? `the approval for this call was denied (${reason}).` : answered);
}

/** true / false / a string reason to block with. */
async function race(call, base, id, pollUrl, ui, event, reason, waitMs, pollMs, end, by) {
  const started = Date.now();
  const deadline = Math.min(Date.now() + waitMs, end);
  let settled = false;
  // What the owner wrote on a denial in the cockpit or on the orb: the model is
  // told it, so a "no, do X instead" is not lost as a bare refusal.
  let ownerMessage = "";

  const fromStore = (async () => {
    while (!settled && Date.now() < deadline) {
      await sleep(pollMs);
      if (settled) break;
      try {
        const row = await call(pollUrl, { method: "GET" });
        const state = readState(row);
        if (typeof row.payload?.message === "string") ownerMessage = row.payload.message;
        if (state !== null) return state;
      } catch {
        // A blip while waiting is not a verdict; the deadline is what turns
        // a gate that never comes back into a block.
      }
    }
    return null;
  })();

  const fromTerminal = ui
    ? (async () => {
        const ok = await ui.confirm(
          `${NAME} gate — ${event.toolName}`,
          `${reason}\n\n${summarise(event.input)}\n\nAllow this call?`,
        );
        if (settled) return null;
        // Only once the row is closed does the terminal's answer count; a row
        // the cockpit answered first keeps the cockpit's answer.
        const row = await call(`${base}/v1/approvals/${encodeURIComponent(id)}/withdraw`, {
          method: "POST",
          body: JSON.stringify({ by }),
        });
        const state = row.status === "expired" ? null : readState(row);
        return state === null ? ok : state;
      })()
    : new Promise(() => {});
  // Once the store has won the race nothing listens to this promise any more,
  // and a write-back that fails then would be an unhandled rejection in omp's
  // own process.
  fromTerminal.catch(() => {});

  try {
    const winner = await Promise.race([fromStore, fromTerminal]);
    if (winner === false && ownerMessage) return `the owner denied this call and said: ${ownerMessage}`;
    if (winner === true || winner === false) return winner;
    // The poll ran out its deadline (the terminal race never resolves on its
    // own), so nobody answered *yet* — the row is still open, and a retry of
    // this same call resumes it instead of parking another.
    return (
      `nobody answered the parked approval within ${Math.round((deadline - started) / 1000)}s, so the call was not` +
      ` allowed. It stays open as ${id}; answer it in the cockpit and run the call again.`
    );
  } catch (err) {
    return `the answer could not be written back to the approvals store (${err.message ?? err}), so it does not count.`;
  } finally {
    settled = true;
  }
}

export default function (pi) {
  const tests = testsAfterEdit();
  if (tests) pi.on("tool_result", tests);
  pi.on("tool_call", async (event, ctx) => {
    try {
      return await decide(event, { ui: ctx.hasUI ? ctx.ui : null });
    } catch (err) {
      // Nothing in decide() is meant to throw; if something does, the call
      // still does not get through on the strength of a bug.
      return block(`failed while deciding (${err?.message ?? err}), so the call was not allowed.`);
    }
  });
}
