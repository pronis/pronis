/**
 * Tells the cockpit's tab row what this omp is doing: working, waiting on the
 * owner, or done (`pane_state.sh`).
 *
 * Loaded with `--hook` by every omp launcher in hai-surface's terminals.toml.
 * It decides nothing and blocks nothing, which is why the plain `omp` launcher
 * may carry it and still be the agent as the owner runs it. The questions
 * omp-hai's gate (`omp_hook.js`) parks never reach omp's approval events, so
 * that hook marks its own.
 */

import { basename } from "node:path";
import { markPane, markSession } from "./pane_state.js";

/** Which conversation the tab is in, so the cockpit resumes that one and Past
 * sessions can tell it is open. Subagents re-fire `session_start` in sessions
 * of their own, which are not the tab's. */
function reportSession(_event, ctx) {
  if (ctx?.agent?.kind === "sub") return;
  const file = ctx?.sessionManager?.getSessionFile?.();
  if (file?.endsWith(".jsonl")) markSession(basename(file, ".jsonl"));
}

/** An ask the cockpit opened this tab for (`PRONIS_PREFILL`, set by the gateway on
 * a launch that carried one) goes into the input box unsent, as Claude's does.
 * `--resume` fires `session_start` too, and its session file already exists;
 * a fresh one is written only at the first assistant message. */
function prefillAsk(_event, ctx) {
  const text = process.env.PRONIS_PREFILL ?? process.env.HAI_PREFILL;
  if (!text || ctx?.agent?.kind === "sub") return;
  if (ctx?.sessionManager?.isSessionOnDisk?.()) return;
  ctx?.ui?.setEditorText?.(text);
}

export default function (pi) {
  // Fresh, --resume and --continue fire start; /new, /resume and /fork a switch.
  pi.on("session_start", (event, ctx) => { reportSession(event, ctx); prefillAsk(event, ctx); });
  pi.on("session_switch", reportSession);
  pi.on("session_branch", reportSession);
  pi.on("agent_start", () => { markPane("working"); });
  // A retry the session already scheduled is not the agent settling.
  pi.on("agent_end", (event) => { if (!event.willContinue) markPane("done"); });
  // A compaction keeps the agent busy even after its turn ended (/compact).
  pi.on("session_before_compact", () => { markPane("compact-start"); });
  pi.on("session_compact", () => { markPane("compact-end"); });
  pi.on("tool_approval_requested", () => { markPane("waiting"); });
  pi.on("tool_approval_resolved", () => { markPane("working"); });
  // `ask` is the agent putting a question to the owner, which waits on him
  // exactly as an approval does.
  pi.on("tool_call", (event) => { if (event.toolName === "ask") markPane("waiting"); });
  pi.on("tool_result", (event) => { if (event.toolName === "ask") markPane("working"); });
}
