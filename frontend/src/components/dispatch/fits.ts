/** Which session these words belong in (wave 1.36): one answer, everywhere.
 *
 *   POST /api/router/fits {text, here?, repo?, want: "place" | "new" | "tile"}
 *     → {fits: [{title, name, computer, state, sure, why, score}], here_fits, new}
 *
 * At most three, best first; `why` is a fact from that session ("You asked
 * about the CSV header there 20 min ago"), never "shares words". No model,
 * nothing sent, nothing written. `want: "tile"` answers only when sure and
 * `here` does not fit; `want: "new"` also gives sessions closed lately.
 *
 * Until the server has /fits (a 404 or 405: an older MindFlock, or before
 * the router's own change lands), the same question is put to what it has
 * today: /api/router/elsewhere for a box that belongs to a session, and
 * /api/router/route for a new one. Their answers are turned into the same
 * shape, with a `why` read from the session's own row (what you last asked
 * it). A hint is never worth an error: anything that fails is no answer. */

import { api, ApiError } from "../../api/client";
import type { Instance } from "../../api/types";

export type FitState = "working" | "idle" | "asleep" | "closed" | "waiting";
export type FitWant = "place" | "new" | "tile";

export interface Fit {
  /** Its title (`<computer>::<name>` for one on another computer). */
  title: string;
  /** What it is called. */
  name: string;
  /** The computer it is on: "" for this one. */
  computer: string;
  state: FitState;
  sure: "yes" | "likely";
  /** One short line a person can check. */
  why: string;
  score: number;
}

export interface Fits {
  fits: Fit[];
  here_fits: boolean | null;
  new: boolean;
}

export const NO_FITS: Fits = { fits: [], here_fits: null, new: true };

/** The server has no /fits: ask what it has instead (kept for the page's
 * life; a server that gains it is seen on the next load). */
let noFitsRoute = false;

/** Tests. */
export function resetFits(): void {
  noFitsRoute = false;
}

/** A correction the router sees nowhere else (POST /api/router/learn): a
 * hint closed, "start new anyway", words moved out of a box. The words count
 * less for `away` and more for `to`. Fire and forget: a computer without the
 * route (an older one) answers 404 and nothing changes. */
export function learnRouter(body: { text: string; away?: string; to?: string }): void {
  const text = String(body.text || "").trim();
  if (!text || (!body.away && !body.to)) return;
  const json: Record<string, string> = { text };
  if (body.away) json.away = body.away;
  if (body.to) json.to = body.to;
  void api("/api/router/learn", { method: "POST", json }).catch(() => null);
}

function clean(raw: unknown): Fits | null {
  if (!raw || typeof raw !== "object") return null;
  const b = raw as Partial<Fits>;
  const fits = (Array.isArray(b.fits) ? b.fits : [])
    .filter((f): f is Fit => !!f && typeof f.title === "string" && !!f.title)
    .slice(0, 3)
    .map((f) => ({
      title: f.title,
      name: String(f.name || f.title.split("::").pop() || f.title),
      computer: String(f.computer || ""),
      state: (["working", "idle", "asleep", "closed", "waiting"].includes(String(f.state)) ? f.state : "idle") as FitState,
      sure: (f.sure === "yes" ? "yes" : "likely") as Fit["sure"],
      why: String(f.why || ""),
      score: Number(f.score) || 0,
    }));
  return { fits, here_fits: typeof b.here_fits === "boolean" ? b.here_fits : null, new: b.new !== false };
}

/** The state a fit is in, read off its row. */
export function rowState(row: Partial<Instance> | null | undefined): FitState {
  if (!row) return "closed";
  if (row.sleeping) return "asleep";
  const act = String(row.activity || "");
  if (act === "working" || act === "starting") return "working";
  if (act === "clarify" || act === "limit" || (row as { asking?: unknown }).asking) return "waiting";
  return "idle";
}

/** Where a row runs: "" for this computer, else its computer's name. */
export function rowComputer(row: Partial<Instance> | null | undefined): string {
  if (!row || !row.device) return "";
  return String(row.device_label || row.device || "");
}

/** What a row is called, without its computer. */
export function rowName(row: Partial<Instance> | null | undefined, title: string): string {
  return String(row?.display_title || title.split("::").pop() || title);
}

/** The first words of what you last asked a session, cut at a word. */
export function lastAsked(row: Partial<Instance> | null | undefined, max = 60): string {
  const t = String(row?.last_prompt || row?.task_headline_prompt || "").replace(/\s+/g, " ").trim();
  if (!t) return "";
  if (t.length <= max) return t;
  const cut = t.slice(0, max);
  const sp = cut.lastIndexOf(" ");
  return (sp > max / 2 ? cut.slice(0, sp) : cut).replace(/[\s,.;:]+$/, "") + "…";
}

/** A fit built from a row, for the answers of the older routes. */
export function fitFromRow(title: string, rows: readonly Partial<Instance>[], sure: "yes" | "likely"): Fit {
  const row = rows.find((r) => r.title === title) || null;
  const asked = lastAsked(row);
  return {
    title,
    name: rowName(row, title),
    computer: rowComputer(row),
    state: rowState(row),
    sure,
    why: asked ? "You last asked it: " + asked : "",
    score: sure === "yes" ? 1 : 0.5,
  };
}

/** The same question, put to the routes a server without /fits has. */
async function older(text: string, want: FitWant, here: string, rows: readonly Partial<Instance>[]): Promise<Fits> {
  if (want !== "new" && here) {
    const b = await api<{ hint?: { title?: string } | null }>("/api/router/elsewhere", { method: "POST", json: { text, here } });
    const t = b?.hint?.title;
    if (!t || t === here) return { ...NO_FITS, here_fits: null };
    return { fits: [fitFromRow(t, rows, "yes")], here_fits: false, new: false };
  }
  if (want === "tile") return NO_FITS;
  const r = await api<{ target?: string | null; new?: boolean; confidence?: string }>("/api/router/route", { method: "POST", json: { text } });
  const t = r?.target || "";
  if (!t || r?.new || t === here) return NO_FITS;
  const sure = r?.confidence === "high" ? "yes" : "likely";
  return { fits: [fitFromRow(t, rows, sure)], here_fits: null, new: false };
}

/** Where `text` fits. `rows`: the session list, for the older routes'
 * answers (who is where, what you last asked it). */
export async function fetchFits(
  q: { text: string; want: FitWant; here?: string; repo?: string },
  rows: readonly Partial<Instance>[] = []
): Promise<Fits> {
  const text = String(q.text || "").trim();
  if (!text) return NO_FITS;
  const here = q.here || "";
  try {
    if (!noFitsRoute) {
      try {
        const body = await api<Fits>("/api/router/fits", {
          method: "POST",
          json: { text, want: q.want, ...(here ? { here } : {}), ...(q.repo ? { repo: q.repo } : {}) },
        });
        const got = clean(body) || NO_FITS;
        // Never the box itself, and for a tile only when sure.
        got.fits = got.fits.filter((f) => f.title !== here && (q.want !== "tile" || f.sure === "yes"));
        return got;
      } catch (err) {
        if (!(err instanceof ApiError) || (err.status !== 404 && err.status !== 405)) throw err;
        noFitsRoute = true;
      }
    }
    return await older(text, q.want, here, rows);
  } catch {
    return NO_FITS;
  }
}

/** "billing-export's work, on ml-rig" (the computer only when it is not
 * this one). */
export function whose(f: Pick<Fit, "name" | "computer">): string {
  return f.name + "'s work" + (f.computer ? ", on " + f.computer : "");
}

/** The tile's line: "This looks like billing-export's work, on ml-rig". */
export function tileLine(f: Pick<Fit, "name" | "computer">): string {
  return "This looks like " + whose(f);
}
