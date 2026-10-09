/**
 * omp's way to `pane_state.sh`: marks the tmux pane this agent runs in as
 * `working`, `waiting` or `done` for the cockpit's tab row.
 */

import { spawnSync } from "node:child_process";

const SCRIPT = new URL("./pane_state.sh", import.meta.url).pathname;

/**
 * Synchronous on purpose: two marks in a row must land in order, and an
 * asynchronous `working` could overtake the `done` that followed it.
 *
 * @param state {"working"|"waiting"|"done"}
 * @param env   the environment to find the pane in; a test hands one without
 *              `TMUX_PANE`, so nothing it runs can mark a real pane.
 */
export function markPane(state, env = process.env) {
  if (!env.TMUX_PANE) return;
  spawnSync("sh", [SCRIPT, state], { env, stdio: "ignore", timeout: 2_000 });
}

/**
 * The cockpit tab this agent runs in (`pane_state.sh name`), or "" outside
 * one: an approval names it so the cockpit marks it seen with that tab.
 */
export function paneName(env = process.env) {
  if (!env.TMUX_PANE) return "";
  const out = spawnSync("sh", [SCRIPT, "name"], { env, encoding: "utf8", timeout: 2_000 });
  return (out.stdout ?? "").trim();
}
