/**
 * Tells the cockpit's tab row what this omp is doing: working, waiting on the
 * owner, or done (`pane_state.sh`).
 *
 * Loaded with `--hook` by both omp launchers in hai-surface's terminals.toml.
 * It decides nothing and blocks nothing, which is why the plain `omp` launcher
 * may carry it and still be the agent as the owner runs it. The questions
 * omp-hai's gate (`omp_hook.js`) parks never reach omp's approval events, so
 * that hook marks its own.
 */

import { markPane } from "./pane_state.js";

export default function (pi) {
  pi.on("agent_start", () => { markPane("working"); });
  // A retry the session already scheduled is not the agent settling.
  pi.on("agent_end", (event) => { if (!event.willContinue) markPane("done"); });
  pi.on("tool_approval_requested", () => { markPane("waiting"); });
  pi.on("tool_approval_resolved", () => { markPane("working"); });
  // `ask` is the agent putting a question to the owner, which waits on him
  // exactly as an approval does.
  pi.on("tool_call", (event) => { if (event.toolName === "ask") markPane("waiting"); });
  pi.on("tool_result", (event) => { if (event.toolName === "ask") markPane("working"); });
}
