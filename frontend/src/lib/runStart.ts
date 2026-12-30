/** Runs, the pure half: reading a box of lines and ticket IDs (Home's
 * field asks the server about the IDs: components/home/groupPlan), the
 * request that starts New's auto-split (SPEC §5 `POST /api/runs`), and the
 * plain-language sentence that says what will happen before anything does.
 *
 * New's box is ONE prompt, however many lines it holds, and only "Auto-split
 * into up to N" hands the question of splitting it to an agent. The server is
 * the authority on what a line IS (`POST /api/runs/preview` resolves ticket
 * IDs against the configured sources). */

import { laneDefault, type Lane } from "./laneActions";
import { laneOfRoute } from "./autopilot";

// --- Reading the box ------------------------------------------------------------

/** A token shaped like a ticket reference: `PAY-412`, `sc-1234`, `#318`,
 * `owner/repo#318`, or a link. Deliberately loose — it only decides that the
 * server should look; the server decides what it is. */
const TICKET_TOKEN = /^(?:[A-Za-z][A-Za-z0-9]{0,15}-\d+|#\d+|[\w.-]+\/[\w.-]+#\d+|https?:\/\/\S+)$/;

export function isTicketToken(tok: string): boolean {
  return TICKET_TOKEN.test(tok.trim());
}

export type LocalItem = { kind: "ticket"; ref: string } | { kind: "task"; text: string };

/** The box, read locally. A line made only of ticket-shaped tokens (spaces or
 * commas between them) is that many tickets; any other non-blank line is one
 * task. Duplicate tickets are kept once. */
export function localItems(text: string): LocalItem[] {
  const out: LocalItem[] = [];
  const seen = new Set<string>();
  for (const raw of String(text || "").split(/\r?\n/)) {
    const line = raw.trim();
    if (!line) continue;
    const toks = line.split(/[\s,]+/).filter(Boolean);
    if (toks.length && toks.every(isTicketToken)) {
      for (const t of toks) {
        const k = t.toLowerCase();
        if (seen.has(k)) continue;
        seen.add(k);
        out.push({ kind: "ticket", ref: t });
      }
    } else {
      out.push({ kind: "task", text: line });
    }
  }
  return out;
}

// --- The server's reading (SPEC §5 POST /api/runs/preview) ----------------------

export interface PreviewItem {
  kind: "ticket" | "task" | string;
  source?: string;
  id?: string;
  ref?: string;
  title?: string;
  text?: string;
  repo?: string;
  title_hint?: string;
  has_session?: boolean;
  error?: string | null;
}

export interface PreviewResponse {
  items: PreviewItem[];
  name_suggestion?: string;
  /** Not read: the New dialog's one default is Settings' (defaultLaneFor). */
  lane_default?: string;
  warnings?: string[];
}

/** Intake's ticked tickets as Home's field's text: one line a ticket, so
 * each is its own card and the group chips (One PR for all, N at a time)
 * show for two or more. The tracker's own ID when it reads as
 * one (PAY-412), else the slug (sc-1234), else the link — which the server
 * also takes — so a ticket whose IDs are bare numbers still resolves to the
 * right one. */
export function startTogetherText(
  tickets: ReadonlyArray<{ slug?: string; url?: string; id: string | number }>
): string {
  return tickets
    .map((t) => {
      const id = String(t.id ?? "").trim();
      const slug = String(t.slug || "").trim();
      if (id && isTicketToken(id)) return id;
      if (slug && isTicketToken(slug)) return slug;
      if (t.url) return String(t.url);
      return slug || id;
    })
    .join("\n");
}

// --- The request -----------------------------------------------------------------

export type Grouping = "each" | "together";

/** "Auto-split into up to N sessions": N's bounds. A split is at least two
 * pieces; the server's own cap (caps.team_runs.max_pieces) is the top. */
export const SPLIT_MIN = 2;
export const SPLIT_DEFAULT = 3;
export const SPLIT_LIMIT_DEFAULT = 8;

export function clampSplit(n: number, limit: number = SPLIT_LIMIT_DEFAULT): number {
  const top = Math.max(SPLIT_MIN, Number.isFinite(limit) ? Math.floor(limit) : SPLIT_LIMIT_DEFAULT);
  if (!Number.isFinite(n)) return Math.min(SPLIT_DEFAULT, top);
  return Math.min(top, Math.max(SPLIT_MIN, Math.round(n)));
}

export const CONCURRENCY_MIN = 1;
export const CONCURRENCY_MAX = 8;
export const CONCURRENCY_DEFAULT = 3;

export function clampConcurrency(n: number): number {
  if (!Number.isFinite(n)) return CONCURRENCY_DEFAULT;
  return Math.min(CONCURRENCY_MAX, Math.max(CONCURRENCY_MIN, Math.round(n)));
}

/** One PR for all (or a split) commits every line into the group's branch —
 * that IS the shape — so fast-track Off means "Commit" there (nothing leaves
 * this machine), and "ask me first" is the group's release, which always
 * asks. The dialog shows exactly what is sent. */
export function oneForAllLane(lane: Lane): Lane {
  return lane === "leave" ? "commit" : lane;
}

export function runBody(o: {
  name: string;
  items: Array<Record<string, string>>;
  lane: Lane;
  askFirst: boolean;
  grouping: Grouping;
  concurrency: number;
  program: string;
  repoPath: string;
  /** "Auto-split into up to N" is ticked: an OPTIONAL split — its lead may
   * decide not to split and do the task itself. */
  split: boolean;
  /** N, sent with a split only. */
  maxPieces?: number;
  /** New's "Make it a git repo first": the server runs git init + a first
   * commit in the folder before the split (a split only). */
  initRepo?: boolean;
}): Record<string, unknown> {
  const together = o.split || o.grouping === "together";
  const lane = together ? oneForAllLane(o.lane) : o.lane;
  const split = o.split
    ? {
        split_optional: true,
        max_pieces: clampSplit(o.maxPieces ?? SPLIT_DEFAULT),
        ...(o.initRepo ? { init_repo: true } : {}),
      }
    : {};
  return {
    name: o.name.trim(),
    items: o.items,
    policy: {
      lane,
      ask_first: !together && lane !== "leave" && o.askFirst,
      grouping: o.split ? "together" : o.grouping,
      release: "ask",
    },
    concurrency: clampConcurrency(o.concurrency),
    program: o.program.trim(),
    repo_path: o.repoPath.trim(),
    split: o.split,
    ...split,
  };
}

/** The fast-track the dialog starts on before the user picks (the owner's
 * rule: "Off unless I pick"):
 *
 *  - a SINGLE new session (one line, the "Set it up myself" form) starts
 *    Off, whatever Settings says;
 *  - a BATCH (a list, tickets, Intake's Start together, a split) starts on
 *    Settings → Workspace "Fast-track goes as far as" — itself Off when unset.
 *
 * The preview's own `lane_default` is not read: the setting is the one
 * default. */
export function defaultLaneFor(batch: boolean, setting: string | null | undefined, route?: string | null): Lane {
  // One session: Settings › Routes & checks "Default route for new sessions"
  // (`/api/config` default_route) when it is a lane route, else Just the
  // agent — an updater's 0.x value never seeds it (0.x started one session
  // at Agent only). A route that is not a lane can't be sent from New yet.
  return batch ? laneDefault(setting) : laneOfRoute(route) || "leave";
}

/** The primary button. One session keeps today's words — an auto-split too,
 * since it may well stay one session; a batch says how many. */
export function startLabel(n: number): string {
  if (n >= 2) return `Start ${n} sessions`;
  return "Create session";
}

// --- The sentence ------------------------------------------------------------------

/** What will happen, in the user's words, from the choices on screen. `lead`
 * is the main clause, `tail` the quieter follow-on; null when there is
 * nothing to say beyond a single session with fast-track off. */
export function summarySentence(o: {
  n: number;
  concurrency: number;
  lane: Lane;
  askFirst: boolean;
  grouping: Grouping;
  split: boolean;
  /** N of "Auto-split into up to N" (a split only). */
  maxPieces?: number;
}): { lead: string; tail: string } | null {
  const together = o.split || (o.n >= 2 && o.grouping === "together");
  const ask = !together && o.lane !== "leave" && o.askFirst;
  const asks = ask ? " Before the first commit it stops and asks you first, in the bell." : "";
  if (o.split) {
    const n = clampSplit(o.maxPieces ?? SPLIT_DEFAULT);
    const lead =
      "One session in a new worktree. Its agent reads the code and decides: not worth splitting, " +
      `it does the task itself; worth it, it proposes up to ${n} workers with separate paths — you ` +
      "approve the split in its Team run tab, then MindFlock starts the workers, fences each to its " +
      "paths and merges them back.";
    const tail =
      o.lane === "pr"
        ? "Either way it then opens one PR — after you say go."
        : o.lane === "merge"
          ? "Either way it then opens one PR and merges it once checks pass — after you say go."
          : o.lane === "push"
            ? "Either way the branch is then pushed — after you say go."
            : "Either way it is committed on its branch and waits for you; nothing is pushed.";
    return { lead, tail: tail + asks };
  }
  if (o.n >= 2) {
    const c = clampConcurrency(o.concurrency);
    const count = c >= o.n ? `${o.n} sessions, all at once.` : `${o.n} sessions, ${c} at a time.`;
    if (o.grouping === "together") {
      const body: Record<Lane, [string, string]> = {
        // (never sent: one for all commits each line — see oneForAllLane)
        leave: [
          " Each one is committed as it finishes and merged into one shared branch.",
          "Nothing is pushed.",
        ],
        commit: [
          " Each one is committed as it finishes and merged into one shared branch.",
          "Nothing is pushed.",
        ],
        push: [
          " Each one is committed as it finishes and merged into one shared branch, which is pushed once all are in.",
          "No PR is opened.",
        ],
        pr: [
          " Each one is committed as it finishes and merged into one shared branch; when all are in and the tests pass, MindFlock opens one PR.",
          "It asks you before it opens it.",
        ],
        merge: [
          " Each one is committed as it finishes and merged into one shared branch; when all are in and the tests pass, MindFlock opens one PR and merges it once checks pass.",
          "It asks you before it opens it.",
        ],
      };
      const [l, t] = body[o.lane];
      return { lead: count + l, tail: t + asks };
    }
    const body: Record<Lane, [string, string]> = {
      leave: [
        " Each one stops when its agent does — nothing is committed.",
        "You'll see each in the rail.",
      ],
      commit: [
        " Each one is committed with a message written from its diff once its agent stops and your hooks pass.",
        "Nothing is pushed.",
      ],
      push: [
        " Each one is committed with a message written from its diff and pushed once its agent stops and your hooks pass.",
        "No PRs are opened.",
      ],
      pr: [
        " Each one is committed with a message written from its diff, pushed and opened as its own PR once its agent stops and your hooks pass.",
        "Nothing merges; each PR shows on its row.",
      ],
      merge: [
        " Each one is committed with a message written from its diff, pushed, opened as its own PR and merged once its checks pass.",
        "Each PR shows on its row.",
      ],
    };
    const [l, t] = body[o.lane];
    return { lead: count + l, tail: t + asks };
  }
  if (o.lane === "leave") return null;
  const one: Record<Exclude<Lane, "leave">, [string, string]> = {
    commit: [
      "When its agent stops and your hooks pass, MindFlock commits it with a message written from its diff.",
      "Nothing is pushed.",
    ],
    push: [
      "When its agent stops and your hooks pass, MindFlock commits it with a message written from its diff and pushes it.",
      "No PR is opened.",
    ],
    pr: [
      "When its agent stops and your hooks pass, MindFlock commits it with a message written from its diff, pushes it and opens a PR.",
      "Nothing merges.",
    ],
    merge: [
      "When its agent stops and your hooks pass, MindFlock commits it, pushes it, opens a PR and merges it once checks pass.",
      "",
    ],
  };
  const [l, t] = one[o.lane];
  return { lead: l, tail: (t + asks).trim() };
}
