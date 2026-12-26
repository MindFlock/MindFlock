/** The New dialog's runs (SPEC §7.C.1). A BATCH — New opened by Intake's
 * "Start together…" — reads the box as "one thing per line, or ticket IDs",
 * shown back as a list of rows; every other opening's box is ONE prompt,
 * started as one session or, with "Let it split into up to N workers" ticked, as an
 * optional split. Plus the choices that decide how far each one is
 * fast-tracked and how they ship.
 *
 * `useRunDraft` owns the state and the server's reading of the box
 * (`POST /api/runs/preview`, debounced, stamped with the text it answers so an
 * overtaken reply can never land); `RunOptions` draws it. NewSessionDialog
 * stays the owner of the box, the buttons and the single-session flow, which
 * is untouched: one plain line never reaches the preview at all.
 *
 * Starting is `POST /api/runs`. MindFlock owns those sessions from then on —
 * the queue, the retries and the shipping are the server's, so the dialog's
 * job ends at a request that says exactly what the sentence under it says. */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../../api/client";
import { errMsg } from "../../lib/format";
import { pathLeaf } from "../../lib/serverPaths";
import { SERVER_NO_TOGETHER, type Lane } from "../../lib/laneActions";
import { ROUTE_LABEL } from "../../lib/autopilot";
import { FastTrackChoice, Seg } from "./FastTrackChoice";
import {
  CONCURRENCY_DEFAULT,
  CONCURRENCY_MAX,
  CONCURRENCY_MIN,
  clampConcurrency,
  defaultLaneFor,
  fallbackName,
  itemRows,
  localItems,
  oneForAllLane,
  requestItems,
  runBody,
  summarySentence,
  type Grouping,
  type ItemRow,
  type PreviewResponse,
} from "../../lib/runStart";
import { Icon } from "../../icons";

/** How long the box must sit still before the server is asked to read it. */
export const PREVIEW_DEBOUNCE_MS = 300;

/** "jira-payments" → "Jira · payments": a source KEY made readable. The
 * server's own label wins when it sends one (the preview carries keys only). */
export function prettySource(key: string): string {
  const k = String(key || "");
  const i = k.indexOf("-");
  const head = i > 0 ? k.slice(0, i) : k;
  const rest = i > 0 ? k.slice(i + 1) : "";
  const cap = head.charAt(0).toUpperCase() + head.slice(1);
  return rest ? cap + " · " + rest : cap;
}

export interface RunDraft {
  /** The box, read locally. */
  items: ReturnType<typeof localItems>;
  /** A batch with something in it: the box is a list of rows. */
  listMode: boolean;
  rows: ItemRow[];
  /** How many sessions a start would make, as the rows show it. */
  count: number;
  previewError: string;
  warnings: string[];
  lane: Lane;
  setLane(l: Lane): void;
  /** The rung this dialog starts on for what is on screen (Off for one
   * session; Settings → Workspace's default for a batch) — `lane` until the
   * user picks. */
  defaultLane: Lane;
  askFirst: boolean;
  setAskFirst(on: boolean): void;
  grouping: Grouping;
  setGrouping(g: Grouping): void;
  /** The server takes "One for all" (caps.team_runs.together). */
  togetherOk: boolean;
  /** One PR for all (or a split): every line is committed into the group's
   * branch, so Off and "ask me first" do not apply (the target shown is the
   * one sent — see runStart.oneForAllLane). */
  oneForAll: boolean;
  concurrency: number;
  setConcurrency(n: number): void;
  name: string;
  setName(n: string): void;
  starting: boolean;
  /** Back to the defaults (Off unless picked, ask-first unticked, one PR per
   * line): New's resetForm, the openings that keep nothing. */
  reset(): void;
  /** Start them: preview first if the reading is stale, refuse with the reason
   * (returned) when a row can't start, else POST /api/runs. */
  start(o: {
    split: boolean;
    /** N of "Let it split into up to N workers" (a split only). */
    maxPieces?: number;
    /** The group's name (a split only; empty lets the server name it). */
    name?: string;
    /** New's "Make it a git repo first" (a split only): git init + a first
     * commit in the folder before the split. */
    initRepo?: boolean;
  }): Promise<
    { ok: true; body: Record<string, unknown>; run: unknown } | { ok: false; error: string }
  >;
}

export function useRunDraft(o: {
  open: boolean;
  text: string;
  repoPath: string;
  program: string;
  /** Settings → Workspace "Fast-track goes as far as" — what a BATCH starts
   * on (Off when unset). A single session starts Off. */
  fasttrackDefault: string | undefined;
  /** Settings › Routes & checks "Default route for new sessions" (`/api/config`
   * default_route): what ONE session starts on when it is a lane route. */
  defaultRoute?: string;
  /** Settings › Routes & checks "Ask me before it ships" (`/api/config`
   * ship_ask_first): where the toggle starts on a fresh opening. */
  askFirstDefault?: boolean;
  /** The dialog is creating ONE session whatever the box holds (the "Set it
   * up myself" form): it starts Off. */
  single?: boolean;
  /** New was opened as a batch (Intake's "Start together…"): the box is a
   * list, one session per line or ticket. Typing never makes one. */
  batch: boolean;
  /** The "Let it split" box is ticked (and the agent can take one): `text` is the
   * one task its lead may split. */
  split: boolean;
  /** caps.team_runs.together — false: every group is one PR per line. */
  togetherOk?: boolean;
}): RunDraft {
  const { open, text, repoPath, program } = o;
  const items = useMemo(() => localItems(text), [text]);
  const listMode = o.batch && items.length > 0;
  const asked = text.trim();

  // The server's reading, stamped with the exact text (and folder) it read.
  const [preview, setPreview] = useState<{
    asked: string;
    repo: string;
    data: PreviewResponse | null;
    error: string;
  } | null>(null);
  // Explicit choices; null = follow the default for what is on screen.
  const [laneChoice, setLaneChoice] = useState<Lane | null>(null);
  const [askFirst, setAskFirst] = useState(o.askFirstDefault === true);
  const askDefault = useRef(o.askFirstDefault === true);
  askDefault.current = o.askFirstDefault === true;
  const [groupingRaw, setGrouping] = useState<Grouping>("each");
  const togetherOk = o.togetherOk === true;
  // One-for-all is never sent to a server that would refuse it.
  const grouping: Grouping = togetherOk ? groupingRaw : "each";
  const [concurrency, setConcurrencyRaw] = useState(CONCURRENCY_DEFAULT);
  const [name, setNameRaw] = useState("");
  const nameTouched = useRef(false);
  const [starting, setStarting] = useState(false);

  // A fresh opening starts clean (the dialog component never unmounts), but
  // only one the dialog chose to start fresh: New calls this from its own
  // resetForm. An opening that keeps the draft (a refused create's reopen, a
  // trip to Intake or Settings with something typed) keeps how far it goes
  // and "Ask me before it ships" with it.
  const reset = useCallback(() => {
    setPreview(null);
    setLaneChoice(null);
    setAskFirst(askDefault.current);
    setGrouping("each");
    setConcurrencyRaw(CONCURRENCY_DEFAULT);
    setNameRaw("");
    nameTouched.current = false;
    setStarting(false);
  }, []);

  const ask = useCallback(
    async (t: string, repo: string): Promise<PreviewResponse> =>
      api<PreviewResponse>("/api/runs/preview", {
        json: { text: t, repo_path: repo, program },
      }),
    [program]
  );

  useEffect(() => {
    if (!open || !listMode || !asked) return;
    if (preview && preview.asked === asked && preview.repo === repoPath) return;
    let live = true;
    const timer = window.setTimeout(async () => {
      try {
        const data = await ask(asked, repoPath);
        if (live) setPreview({ asked, repo: repoPath, data, error: "" });
      } catch (err) {
        if (live) setPreview({ asked, repo: repoPath, data: null, error: errMsg(err) });
      }
    }, PREVIEW_DEBOUNCE_MS);
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
    // `preview` is read for its stamp only; depending on it would re-arm the
    // timer on every answer.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, listMode, asked, repoPath, ask]);

  const fresh = preview && preview.asked === asked && preview.repo === repoPath ? preview : null;

  // The server's suggested name, never over one the user typed. Between
  // answers (the box just changed) the last suggestion stays rather than
  // flickering to the local fallback and back.
  useEffect(() => {
    if (nameTouched.current || !listMode) return;
    const sug = fresh?.data?.name_suggestion || "";
    if (sug) setNameRaw(sug);
    else setNameRaw((cur) => cur || fallbackName(items));
  }, [fresh?.data?.name_suggestion, listMode, items]);

  const repoLabel = pathLeaf(repoPath);
  const rows = useMemo(
    () => (listMode ? itemRows(items, fresh?.data ?? null, repoLabel, prettySource) : []),
    [listMode, items, fresh, repoLabel]
  );

  // "Off unless I pick": one session starts Off; a batch (a list, tickets,
  // a split) starts on Settings → Workspace's default. An explicit pick wins.
  const oneForAll =
    o.split || (listMode && grouping === "together" && (rows.length || items.length) >= 2);
  const batch = !o.single && (listMode || o.split);
  const chosen = laneChoice ?? defaultLaneFor(batch, o.fasttrackDefault, o.defaultRoute);
  const lane = oneForAll ? oneForAllLane(chosen) : chosen;

  const start: RunDraft["start"] = async ({ split, maxPieces, name: splitName, initRepo }) => {
    if (starting) return { ok: false, error: "" };
    setStarting(true);
    try {
      if (split) {
        // The whole box is the one task: never read as a list, never
        // previewed. The server names the group from it unless the form did.
        if (!asked) return { ok: false, error: "Nothing to start — describe the task first." };
        const body = runBody({
          name: splitName || "",
          items: [{ kind: "task", text: asked }],
          lane,
          askFirst,
          grouping: "together",
          concurrency,
          program,
          repoPath,
          split: true,
          maxPieces,
          initRepo,
        });
        try {
          const r = await api<{ run?: unknown }>("/api/runs", { json: body });
          return { ok: true, body, run: r?.run ?? null };
        } catch (err) {
          return { ok: false, error: errMsg(err) };
        }
      }
      let data = fresh?.data ?? null;
      if (!data) {
        try {
          data = await ask(asked, repoPath);
          setPreview({ asked, repo: repoPath, data, error: "" });
        } catch (err) {
          return { ok: false, error: "Couldn't read the list: " + errMsg(err) };
        }
      }
      const bad = data.items.filter((i) => i.error);
      if (bad.length) {
        const refs = bad.map((b) => b.ref || b.id || b.text || "?").join(", ");
        return {
          ok: false,
          error: `${refs} couldn't be found — remove ${bad.length === 1 ? "it" : "them"} or fix the ID first.`,
        };
      }
      const req = requestItems(data);
      if (!req.length)
        return {
          ok: false,
          error: "Nothing to start — type a line or a ticket ID.",
        };
      const body = runBody({
        name: name || fallbackName(items),
        items: req,
        lane,
        askFirst,
        grouping: req.length >= 2 ? grouping : "each",
        concurrency,
        program,
        repoPath,
        split: false,
      });
      try {
        const r = await api<{ run?: unknown }>("/api/runs", { json: body });
        return { ok: true, body, run: r?.run ?? null };
      } catch (err) {
        return { ok: false, error: errMsg(err) };
      }
    } finally {
      setStarting(false);
    }
  };

  return {
    items,
    listMode,
    rows,
    count: rows.length || items.length,
    previewError: listMode && fresh?.error ? fresh.error : "",
    warnings: fresh?.data?.warnings || [],
    lane,
    setLane: setLaneChoice,
    defaultLane: defaultLaneFor(batch, o.fasttrackDefault, o.defaultRoute),
    askFirst: oneForAll ? false : askFirst,
    setAskFirst,
    grouping,
    setGrouping,
    togetherOk,
    oneForAll,
    concurrency,
    setConcurrency: (n) => setConcurrencyRaw(clampConcurrency(n)),
    name,
    setName: (n) => {
      nameTouched.current = true;
      setNameRaw(n);
    },
    starting,
    start,
    reset,
  };
}

// --- Drawing it -------------------------------------------------------------------

/** The parsed list: kind chip, ref, title, where it comes from, ✕. A ticket
 * that didn't resolve is red with the server's reason — never quietly a task. */
export function RunItems({ rows, onRemove }: { rows: ItemRow[]; onRemove(row: ItemRow): void }) {
  if (!rows.length) return null;
  return (
    <div className="rt-items" role="list" aria-label="What will start">
      {rows.map((r) => (
        <div
          key={r.key}
          role="listitem"
          className={
            "rt-item rt-" + r.kind + (r.error ? " rt-err" : "") + (r.pending ? " rt-pending" : "")
          }
          title={r.error || undefined}
        >
          <span className="rt-kind">{r.kind === "ticket" ? "TICKET" : "TASK"}</span>
          {r.kind === "ticket" && <span className="rt-ref">{r.ref}</span>}
          <span className="rt-title">
            {r.error ? (
              r.error
            ) : r.pending ? (
              <span className="muted">looking it up…</span>
            ) : (
              r.title
            )}
          </span>
          <span className="rt-where">{r.where}</span>
          <button
            type="button"
            className="rt-x"
            aria-label={"Remove " + (r.ref || r.title)}
            title="Take this one out of the list"
            onClick={() => onRemove(r)}
          >
            <Icon name="x" size={12} />
          </button>
        </div>
      ))}
    </div>
  );
}

/** Is the New dialog's single-session Options fold remembered open? Per
 * browser, and only ever a convenience: storage that throws reads as closed. */
const OPTIONS_OPEN_KEY = "mf_new_options_open";

function readOptionsOpen(): boolean {
  try {
    return localStorage.getItem(OPTIONS_OPEN_KEY) === "1";
  } catch {
    return false;
  }
}

function rememberOptionsOpen(on: boolean) {
  try {
    localStorage.setItem(OPTIONS_OPEN_KEY, on ? "1" : "0");
  } catch {
    /* private window / blocked storage: the fold just starts closed */
  }
}

/** The folded Options line: what a closed fold is holding, so nothing it hides
 * is a surprise. */
export function optionsSummary(lane: Lane, askFirst: boolean): string {
  return "Options · Route: " + ROUTE_LABEL[lane] + (askFirst ? ", asks first" : "");
}

/** Everything under the list: the fast-track (always), the batch rows (two or
 * more), the split box (passed in — it is shared with the single flow), and
 * the sentence that says what all of it means.
 *
 * For ONE session (and a split, which is one task) all of that sits in a fold
 * whose summary names the rung, closed by default: a first-time user's New is
 * one box and three buttons, and the choices are a click away with their value
 * already on screen. It opens by itself when the rung is not the default one
 * (a pick carried over from a list, say), stays open while Split is ticked —
 * the split's own rows live in it — and remembers being left open. A list
 * renders unfolded: those rows ARE what a list is choosing. */
export function RunOptions({
  draft,
  n,
  split,
  maxPieces,
  splitBox,
  repoPicker,
}: {
  draft: RunDraft;
  /** How many sessions this would start (1 for the single flow). */
  n: number;
  split: boolean;
  /** N of "Let it split into up to N workers" — what the sentence promises. */
  maxPieces?: number;
  splitBox: React.ReactNode;
  /** The folder the typed tasks (or a split's lead) start in — only when one
   * needs a folder. A list carries it on the Group as row; a split gets a
   * row of its own. */
  repoPicker?: React.ReactNode;
}) {
  const many = n >= 2 && !split;
  const single = n < 2 && !split;
  const offDefault = draft.lane !== draft.defaultLane;
  const [foldOpen, setFoldOpen] = useState(readOptionsOpen);
  // Opens (never closes) as the rung leaves the default, so a choice the user
  // cannot see is never what a start sends; the summary would say it anyway.
  useEffect(() => {
    if (single && offDefault) setFoldOpen(true);
  }, [single, offDefault]);
  const oneForAll = split || (n >= 2 && draft.grouping === "together");
  const sum = summarySentence({
    n,
    concurrency: draft.concurrency,
    lane: draft.lane,
    askFirst: draft.askFirst,
    grouping: draft.grouping,
    split,
    maxPieces,
  });
  const body = (
    <>
      <div className="rt-row rt-row-top">
        <span className="rt-label">{many ? "Each one's route" : "Route"}</span>
        <div className="rt-ctl">
          <FastTrackChoice
            routes
            id="new-lane"
            label={many ? "Each one's route" : "Route"}
            value={draft.lane}
            onChange={draft.setLane}
            askFirst={draft.askFirst}
            onAskFirst={draft.setAskFirst}
            disabledReason={
              oneForAll
                ? {
                    leave:
                      "One PR for all commits each line into the team run's branch — Commit keeps it all on this machine",
                  }
                : undefined
            }
            askReason={
              oneForAll
                ? "One PR for all always asks you before the one PR — its lines are committed into the team run's branch as they finish"
                : undefined
            }
          />
        </div>
      </div>
      {many && (
        <>
          <div className="rt-row">
            <span className="rt-label">PRs</span>
            <div className="rt-ctl">
              <Seg
                id="new-grouping"
                label="PRs"
                value={draft.grouping}
                options={[
                  { v: "each", label: "One per line" },
                  {
                    v: "together",
                    label: "One for all",
                    disabled: !draft.togetherOk,
                    title: draft.togetherOk
                      ? "Merge them into one branch first, then open one PR"
                      : SERVER_NO_TOGETHER,
                  },
                ]}
                onChange={draft.setGrouping}
              />
              <span className="rt-hint">
                {draft.togetherOk ? "one-for-all merges them into one branch first" : SERVER_NO_TOGETHER}
              </span>
            </div>
          </div>
          <div className="rt-row">
            <span className="rt-label">At a time</span>
            <div className="rt-ctl">
              <div className="rt-step" role="group" aria-label="At a time">
                <button
                  className="rt-step-btn"
                  type="button"
                  aria-label="Fewer at a time"
                  disabled={draft.concurrency <= CONCURRENCY_MIN}
                  onClick={() => draft.setConcurrency(draft.concurrency - 1)}
                >
                  −
                </button>
                <span id="new-concurrency" aria-live="polite">
                  {draft.concurrency}
                </span>
                <button
                  className="rt-step-btn"
                  type="button"
                  aria-label="More at a time"
                  disabled={draft.concurrency >= CONCURRENCY_MAX}
                  onClick={() => draft.setConcurrency(draft.concurrency + 1)}
                >
                  +
                </button>
              </div>
              <span className="rt-hint">the rest wait in the team run, not in your grid</span>
            </div>
          </div>
          <div className="rt-row">
            <span className="rt-label">Team run name</span>
            <div className="rt-ctl">
              <input
                id="new-group-name"
                className="rt-name"
                type="text"
                value={draft.name}
                maxLength={60}
                spellCheck={false}
                autoComplete="off"
                onChange={(e) => draft.setName(e.target.value)}
              />
              {repoPicker && (
                <>
                  <span className="rt-hint">tasks start in</span>
                  {repoPicker}
                </>
              )}
            </div>
          </div>
        </>
      )}
      {split && repoPicker && (
        <div className="rt-row">
          <span className="rt-label">Starts in</span>
          <div className="rt-ctl">
            {repoPicker}
            <span className="rt-hint">it gets a new worktree there</span>
          </div>
        </div>
      )}
      {splitBox}
      {sum && (
        <p className="rt-sum" aria-live="polite">
          {sum.lead} {sum.tail && <span className="muted">{sum.tail}</span>}
        </p>
      )}
    </>
  );
  if (many) return <div className="rt-opts">{body}</div>;
  // One <details> for a single line AND a split, so ticking Split (whose box is
  // inside) does not remount the box out from under the click that ticked it.
  return (
    <div className="rt-opts">
      <details
        id="new-options"
        className="rt-fold"
        open={split || foldOpen}
        onToggle={(e) => {
          if (!split) setFoldOpen(e.currentTarget.open);
        }}
      >
        <summary
          title={split ? "Stays open while “Let it split into workers” is ticked" : undefined}
          onClick={(e) => {
            // A split's rows live in here; closing it would hide what a
            // start is about to do.
            if (split) {
              e.preventDefault();
              return;
            }
            rememberOptionsOpen(!foldOpen);
          }}
        >
          {optionsSummary(draft.lane, draft.askFirst)}
        </summary>
        <div className="rt-fold-body">{body}</div>
      </details>
    </div>
  );
}
