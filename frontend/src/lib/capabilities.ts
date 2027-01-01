/** What each agent CLI can and can't do in MindFlock 1.0 (backend
 * providers/capabilities.py, served on `GET /api/providers` as
 * `capabilities`: one row per feature, `{feature, title, has, words}`).
 * Where `has` is false, `words` is the sentence to show instead of a
 * control that does nothing (docs/qa/all-agents-words.md): "Cline doesn't
 * sleep: it can't resume its conversation, so it stays running."
 *
 * A session row names its agent by `provider` (the resolved provider name,
 * core/snapshot.py). Before the providers list is in, nothing is known:
 * every reader treats unknown as "has it" (the old behaviour), never as a
 * refusal it can't explain. */


export type Feature =
  | "launch"
  | "resume"
  | "seed"
  | "activity"
  | "permission"
  | "question"
  | "plan"
  | "wake"
  | "usage"
  | "mcp"
  | "model";

export interface CapabilityRow {
  feature: Feature | string;
  title?: string;
  has: boolean;
  words?: string | null;
}

export interface ProviderCaps {
  name?: string;
  label?: string;
  capabilities?: CapabilityRow[];
}

/** Where the cached `/api/providers` answer is read from: state/queries
 * registers its cache (this module imports nothing, so the session state,
 * the rows and the action table can all read it without an import loop). */
let source: () => ProviderCaps[] | null | undefined = () => null;
export function readProvidersFrom(fn: () => ProviderCaps[] | null | undefined): void {
  source = fn;
}

/** The cached `/api/providers` answer (state/queries providersQuery). */
export function cachedProviders(): ProviderCaps[] {
  try {
    return source() || [];
  } catch {
    return [];
  }
}

/** The sentence for an agent lacking `feature`, "" when it has it or
 * nothing is known yet. Pure over `providers`. */
export function lacksWords(providers: readonly ProviderCaps[] | null | undefined, provider: string | null | undefined, feature: Feature): string {
  if (!provider || !providers) return "";
  const p = providers.find((x) => x && x.name === provider);
  const row = p?.capabilities?.find((r) => r && r.feature === feature);
  if (!row || row.has !== false) return "";
  return String(row.words || "").trim();
}

/** Whether the agent has `feature`: true unless the list says it lacks it. */
export function hasFeature(providers: readonly ProviderCaps[] | null | undefined, provider: string | null | undefined, feature: Feature): boolean {
  if (!provider || !providers) return true;
  const p = providers.find((x) => x && x.name === provider);
  const row = p?.capabilities?.find((r) => r && r.feature === feature);
  return !row || row.has !== false;
}

/** {@link lacksWords} over the cached list (for code outside React). */
export function lacks(provider: string | null | undefined, feature: Feature): string {
  return lacksWords(cachedProviders(), provider, feature);
}
