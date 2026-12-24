/** The desktop app's first-run hand-off (SPEC §10.1). On a computer without
 * the engine, the desktop app's own page is the first run's step 1: the
 * person picks the agent there while MindFlock installs underneath, and may
 * go on to step 2 or skip setup. When the server answers, the app opens with
 * where that card was (electron/main.js `cardQuery`), beside `?setup=1`:
 *
 *   fr_step=1|2    the step to open on (2 only for an agent already installed)
 *   fr_agent=<id>  the agent picked there
 *   fr_skip=1      Skip setup was pressed there: no card
 *
 * Read once per page and taken out of the address, so a reload doesn't
 * hand it over again. */

import { clampStep, type FirstRunStep } from "./onboarding";

export interface FirstRunHandoff {
  /** The step the desktop card was on, or null without a hand-off. */
  step: FirstRunStep | null;
  /** The agent picked there ('' when none). */
  agent: string;
  skipped: boolean;
}

const NONE: FirstRunHandoff = { step: null, agent: "", skipped: false };
const KEYS = ["fr_step", "fr_agent", "fr_skip"];

export function readFirstRunHandoff(search: string): FirstRunHandoff {
  const p = new URLSearchParams(search);
  if (!KEYS.some((k) => p.has(k))) return NONE;
  const agent = p.get("fr_agent") ?? "";
  return {
    step: p.has("fr_step") ? clampStep(p.get("fr_step")) : null,
    agent: /^[a-z0-9-]{1,32}$/.test(agent) ? agent : "",
    skipped: p.get("fr_skip") === "1",
  };
}

let taken: FirstRunHandoff | null = null;

/** The hand-off, read from the address the first time and then kept for the
 * page's life; the parameters are removed from the address. */
export function takeFirstRunHandoff(
  loc: { search: string; pathname: string; hash: string } = window.location,
  hist: { replaceState(data: unknown, unused: string, url?: string): void } = window.history
): FirstRunHandoff {
  if (taken) return taken;
  taken = readFirstRunHandoff(loc.search);
  if (taken !== NONE) {
    const p = new URLSearchParams(loc.search);
    for (const k of KEYS) p.delete(k);
    const q = p.toString();
    try {
      hist.replaceState(null, "", loc.pathname + (q ? "?" + q : "") + loc.hash);
    } catch {
      /* an address we can't rewrite: the hand-off is still kept here */
    }
  }
  return taken;
}

/** The agent the person picked on the desktop app's card, for step 1's
 * prefill ('' when there was none). */
export function handoffAgent(): string {
  return taken?.agent ?? "";
}

/** Tests: forget what was taken. */
export function resetFirstRunHandoff(): void {
  taken = null;
}
