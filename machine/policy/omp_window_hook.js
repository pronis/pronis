/**
 * Keeps omp's context window for the `hai` provider equal to what hai-context
 * reports for the model now running (`GET /v1/window`), so the status bar and
 * compaction follow a switch of the model behind `any-local`.
 *
 * Loaded with `--hook` by omp-hai. omp's own model discovery reads a window
 * once at launch and caches it, so it cannot follow a switch; the models file
 * only carries the start value. Any failure leaves the model as it is.
 */

const PROVIDER = "hai";
const FETCH_TIMEOUT_MS = 2_000;

/** The window hai-context reports for `model`, or null when it cannot say. */
async function windowFor(model) {
  const token = process.env.PRONIS_TOKEN ?? process.env.HAI_TOKEN;
  if (!token) return null;
  const base = model.baseUrl || `${(process.env.PRONIS_CONTEXT_URL ?? process.env.HAI_CONTEXT_URL) || "http://127.0.0.1:18701"}/v1`;
  try {
    const res = await fetch(`${base.replace(/\/$/, "")}/window?model=${encodeURIComponent(model.id)}`, {
      headers: { authorization: `Bearer ${token}` },
      signal: AbortSignal.timeout(FETCH_TIMEOUT_MS),
    });
    if (!res.ok) return null;
    const { window, source } = await res.json();
    // "configured" is hai-context's one fallback number, not the model's: the catalogue knows better.
    if (source === "configured") return null;
    return Number.isInteger(window) && window > 0 ? window : null;
  } catch {
    return null;
  }
}

/** registerProvider replaces every model of the provider, so each one is passed
 * again as it is; only the active one takes the new window. */
function modelConfig(model, active, window) {
  const { id, name, api, kind, reasoning, thinking, input, cost, premiumMultiplier,
    contextWindow, maxTokens, preferWebsockets, headers, compat } = model;
  const mine = id === active.id;
  return { id, name, api, kind, reasoning, thinking, input, cost, premiumMultiplier, preferWebsockets, headers, compat,
    contextWindow: mine ? window : contextWindow,
    maxTokens: mine ? Math.min(maxTokens, window) : maxTokens };
}

async function follow(pi, ctx) {
  try {
    const active = ctx?.model;
    if (active?.provider !== PROVIDER) return;
    const window = await windowFor(active);
    if (window === null || window === active.contextWindow) return;
    const models = ctx.modelRegistry.getAll().filter((m) => m.provider === PROVIDER);
    // Same values as the provider's entry in omp-hai-models.yml: this config
    // replaces that entry, and the API key is the env var's name.
    pi.registerProvider(PROVIDER, {
      baseUrl: active.baseUrl, apiKey: "PRONIS_TOKEN", api: active.api, authHeader: true,
      // The provider's own headers too (a lane's priority and kind): they are not on any model.
      headers: await ctx.modelRegistry.getProviderHeaders?.(PROVIDER),
      models: models.map((m) => modelConfig(m, active, window)),
    });
    // Registering leaves the session on its old model object, which still has the old window.
    const fresh = ctx.modelRegistry.find(PROVIDER, active.id);
    if (fresh) await pi.setModel(fresh);
  } catch {
    // The window is a nicety; it must never break a prompt.
  }
}

export default function (pi) {
  pi.on("session_start", (_event, ctx) => follow(pi, ctx));
  pi.on("before_agent_start", (_event, ctx) => follow(pi, ctx));
}
