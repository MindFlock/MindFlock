/** What the person's guard hooks (backend core.user_guards) did to an
 * ALLOWED request, said once, wherever the request came from: a prompt sent
 * rewritten (the original stays in the answer beside it), or a hook that
 * failed and let the request through (fail-open). A denial needs nothing
 * here: it is a 403 whose `error` names the hook and its reason, which every
 * caller already shows. */

export interface GuardBody {
  allowed?: boolean;
  rewritten?: boolean;
  original?: string;
  sent_text?: string;
  warnings?: string[];
}

const clip = (s: string, n = 80) => (s.length > n ? s.slice(0, n - 1) + "…" : s);

/** The toast line for an answer's `guard` object, or "" when there is
 * nothing to say. */
export function guardNoticeText(body: unknown): string {
  if (!body || typeof body !== "object") return "";
  const g = (body as { guard?: GuardBody }).guard;
  if (!g || typeof g !== "object") return "";
  const parts: string[] = [];
  if (g.rewritten) {
    parts.push(
      "Your guard hook rewrote this prompt: sent “" +
        clip(String(g.sent_text ?? "")) +
        "” instead of “" +
        clip(String(g.original ?? "")) +
        "”"
    );
  }
  for (const w of Array.isArray(g.warnings) ? g.warnings : []) parts.push(String(w));
  return parts.join(" · ");
}

/** Cheap pre-check on the raw answer text before parsing it. */
export function mayCarryGuard(text: string): boolean {
  return text.includes('"guard"');
}
