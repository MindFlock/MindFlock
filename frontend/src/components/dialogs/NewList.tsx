/** The New dialog's run (SPEC §7.C.1): the form's "Let it split into up to N
 * workers", started as one team run whose lead may split the task. Plus the
 * choices that decide how far it is fast-tracked and how it ships. Several
 * sessions at once (one a line, ticket IDs) start from Home's field
 * (components/home/groupPlan), not here.
 *
 * `useRunDraft` owns the route and ask-first state and the start.
 * NewSessionDialog stays the owner of the box, the buttons and the
 * single-session flow, which is untouched.
 *
 * Starting is `POST /api/runs`. MindFlock owns those sessions from then on —
 * the queue, the retries and the shipping are the server's, so the dialog's
 * job ends at a request that says exactly what the sentence under it says. */

import { useCallback, useRef, useState } from "react";
import { api } from "../../api/client";
import { errMsg } from "../../lib/format";
import { type Lane } from "../../lib/laneActions";
import { CONCURRENCY_DEFAULT, defaultLaneFor, oneForAllLane, runBody, type Grouping } from "../../lib/runStart";

export interface RunDraft {
  lane: Lane;
  setLane(l: Lane): void;
  /** The rung this dialog starts on for what is on screen (the route for
   * one session; Settings → Workspace's default for a split) — `lane` until
   * the user picks. */
  defaultLane: Lane;
  askFirst: boolean;
  setAskFirst(on: boolean): void;
  /** A split is always one PR for all ("together"). */
  grouping: Grouping;
  /** The server takes "One for all" (caps.team_runs.together). */
  togetherOk: boolean;
  /** A split: its pieces are committed into the group's branch, so Off and
   * "ask me first" do not apply (see runStart.oneForAllLane). */
  oneForAll: boolean;
  concurrency: number;
  starting: boolean;
  /** Back to the defaults (the route unless picked, ask-first as Settings
   * has it): New's resetForm, the openings that keep nothing. */
  reset(): void;
  /** Start it: POST /api/runs, or the reason it didn't (returned). */
  start(o: {
    split: boolean;
    /** N of "Let it split into up to N workers". */
    maxPieces?: number;
    /** The group's name (empty lets the server name it). */
    name?: string;
    /** New's "Make it a git repo first": git init + a first commit in the
     * folder before the split. */
    initRepo?: boolean;
  }): Promise<{ ok: true; body: Record<string, unknown>; run: unknown } | { ok: false; error: string }>;
}

export function useRunDraft(o: {
  open: boolean;
  text: string;
  repoPath: string;
  program: string;
  /** Settings → Workspace "Fast-track goes as far as" — what a split starts
   * on (Off when unset). A single session starts on its route. */
  fasttrackDefault: string | undefined;
  /** Settings › Routes & checks "Default route for new sessions" (`/api/config`
   * default_route): what ONE session starts on when it is a lane route. */
  defaultRoute?: string;
  /** Settings › Routes & checks "Ask me before it ships" (`/api/config`
   * ship_ask_first): where the toggle starts on a fresh opening. */
  askFirstDefault?: boolean;
  /** The dialog is creating ONE session (the "Set it up myself" form). */
  single?: boolean;
  /** The "Let it split" box is ticked (and the agent can take one): `text` is the
   * one task its lead may split. */
  split: boolean;
  /** caps.team_runs.together. */
  togetherOk?: boolean;
}): RunDraft {
  const { text, repoPath, program } = o;
  const asked = text.trim();
  // Explicit choices; null = follow the default for what is on screen.
  const [laneChoice, setLaneChoice] = useState<Lane | null>(null);
  const [askFirst, setAskFirst] = useState(o.askFirstDefault === true);
  const askDefault = useRef(o.askFirstDefault === true);
  askDefault.current = o.askFirstDefault === true;
  const [starting, setStarting] = useState(false);

  // A fresh opening starts clean (the dialog component never unmounts), but
  // only one the dialog chose to start fresh: New calls this from its own
  // resetForm. An opening that keeps the draft (a refused create's reopen, a
  // trip to Intake or Settings with something typed) keeps how far it goes
  // and "Ask me before it ships" with it.
  const reset = useCallback(() => {
    setLaneChoice(null);
    setAskFirst(askDefault.current);
    setStarting(false);
  }, []);

  const oneForAll = o.split;
  const many = !o.single && o.split;
  const chosen = laneChoice ?? defaultLaneFor(many, o.fasttrackDefault, o.defaultRoute);
  const lane = oneForAll ? oneForAllLane(chosen) : chosen;

  const start: RunDraft["start"] = async ({ split, maxPieces, name, initRepo }) => {
    if (starting) return { ok: false, error: "" };
    if (!split) return { ok: false, error: "" };
    setStarting(true);
    try {
      // The whole box is the one task: never read as a list. The server
      // names the group from it unless the form did.
      if (!asked) return { ok: false, error: "Nothing to start — describe the task first." };
      const body = runBody({
        name: name || "",
        items: [{ kind: "task", text: asked }],
        lane,
        askFirst,
        grouping: "together",
        concurrency: CONCURRENCY_DEFAULT,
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
    } finally {
      setStarting(false);
    }
  };

  return {
    lane,
    setLane: setLaneChoice,
    defaultLane: defaultLaneFor(many, o.fasttrackDefault, o.defaultRoute),
    askFirst: oneForAll ? false : askFirst,
    setAskFirst,
    grouping: "together",
    togetherOk: o.togetherOk === true,
    oneForAll,
    concurrency: CONCURRENCY_DEFAULT,
    starting,
    start,
    reset,
  };
}
