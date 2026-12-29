/**
 * After each edit a sandboxed coding agent makes, run the tests that edit can affect and add what they
 * say to the edit's own result (`background/run_tests.py --limit`, `docs/coding-lane.md`).
 *
 * `omp_hook.js` registers it, and only where PRONIS_TESTS_AFTER_EDIT names a number of seconds: the
 * coding lane sets it for a run confined under bwrap. Code an agent just wrote runs here without the
 * permission gate being asked, so nothing outside a sandbox may set it.
 */

import { spawn } from "node:child_process";

const EDITS = new Set(["edit", "write"]);

/** omp drops a handler's answer after 30 s, so a test that hangs is killed before that. */
const KILL_MS = 25_000;

const COMMAND = ["python3", "/opt/pronis-tests.py"];

/** The command prints 2,000 characters at most; only a test that writes past it could send more. */
const MAX_OUT = 100_000;

/** The command's output, or why there is none. Its whole process group ends with it. */
function run(command, seconds, since, killMs) {
  return new Promise((resolve) => {
    let out = "";
    const child = spawn(command[0], [...command.slice(1), "--limit", String(seconds)],
      { stdio: ["ignore", "pipe", "pipe"], detached: true, env: { ...process.env, PRONIS_TESTS_SINCE: String(since / 1000) } });
    const end = (text) => {
      clearTimeout(timer);
      try { process.kill(-child.pid, "SIGKILL"); } catch { /* it already ended */ }
      resolve(text);
    };
    const timer = setTimeout(() => end(`they did not finish within ${killMs / 1000} s and were stopped`), killMs);
    child.stdout.on("data", (data) => { if (out.length < MAX_OUT) out += data; });
    child.stderr.on("data", (data) => { if (out.length < MAX_OUT) out += data; });
    child.on("error", (err) => end(`they could not be started (${err.message})`));
    child.on("exit", () => setTimeout(() => end(out.trim()), 50));
  });
}

/** The `tool_result` handler, or null where no seconds are set. */
export function testsAfterEdit({ env = process.env, command = COMMAND, killMs = KILL_MS } = {}) {
  const seconds = Number(env.PRONIS_TESTS_AFTER_EDIT);
  if (!(seconds > 0)) return null;
  let last = "";
  // What was written since the previous run started is what this run is about, a file changed from a shell too.
  let since = Date.now();
  return async (event) => {
    if (event.isError || !EDITS.has(event.toolName)) return undefined;
    const from = since;
    since = Date.now();
    const said = await run(command, seconds, from, killMs);
    if (!said) return undefined;
    // The same long failure after every edit of one change would fill a small model's window.
    const same = said.replace(/ in [\d.]+s\b.*/g, "");
    const text = same === last && said.includes("\n") ? "the same failures as after your previous edit" : said;
    last = same;
    return { content: [...(event.content ?? []), { type: "text", text: `Tests this edit can affect: ${text}` }] };
  };
}
