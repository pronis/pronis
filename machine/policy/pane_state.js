/**
 * omp's way to `pane_state.sh`: marks the tmux pane this agent runs in as
 * `working`, `waiting` or `done` for the cockpit's tab row.
 */

import { spawnSync } from "node:child_process";
import { appendFileSync } from "node:fs";

const SCRIPT = new URL("./pane_state.sh", import.meta.url).pathname;

/**
 * Runs `pane_state.sh args` with `input` on stdin. Inside the tab sandbox
 * (`tab_sandbox.py`) there is no tmux socket, since it would let the agent type
 * into every other tab: the call goes as one JSON line to the relay file, and
 * the launcher outside runs it after checking it.
 */
function run(args, env, input) {
  const relay = env.PRONIS_PANE_RELAY ?? env.HAI_PANE_RELAY;
  if (relay) {
    try { appendFileSync(relay, JSON.stringify({ args, input: input ?? "" }) + "\n"); } catch {}
    return;
  }
  spawnSync("sh", [SCRIPT, ...args], {
    env, input, stdio: [input === undefined ? "ignore" : "pipe", "ignore", "ignore"], timeout: 2_000,
  });
}

/**
 * Synchronous on purpose: two marks in a row must land in order, and an
 * asynchronous `working` could overtake the `done` that followed it.
 *
 * @param state {"working"|"waiting"|"done"|"compact-start"|"compact-end"}
 * @param env   the environment to find the pane in; a test hands one without
 *              `TMUX_PANE`, so nothing it runs can mark a real pane.
 */
export function markPane(state, env = process.env) {
  if (!env.TMUX_PANE) return;
  run([state], env);
}

/**
 * Records the conversation this pane is in, as Claude Code's SessionStart
 * hook does, so the cockpit can resume it and match it in Past sessions.
 *
 * @param id  the session file's stem, `<ISO stamp>_<id>`
 */
export function markSession(id, env = process.env) {
  if (!env.TMUX_PANE || !id) return;
  run(["session"], env, JSON.stringify({ session_id: id }));
}

/**
 * The cockpit tab this agent runs in (`pane_state.sh name`), or "" outside
 * one: an approval names it so the cockpit marks it seen with that tab.
 */
export function paneName(env = process.env) {
  if (!env.TMUX_PANE) return "";
  if (env.PRONIS_PANE_RELAY ?? env.HAI_PANE_RELAY) return env.PRONIS_PANE_NAME ?? env.HAI_PANE_NAME ?? "";
  const out = spawnSync("sh", [SCRIPT, "name"], { env, encoding: "utf8", timeout: 2_000 });
  return (out.stdout ?? "").trim();
}
