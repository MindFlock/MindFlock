/** A team is one thing (SPEC §5.2.2, OD-91, T-180): the lead's Team tab, the
 * lead's menu "Team · 3 workers ›", and the one question closing a lead asks.
 *
 *   Team tab     each worker's state, the last thing it reported, its
 *                changed files, "Open its card" when it has one; then the
 *                team's changes in one list, a file two of them changed
 *                marked "changed by worker-ui and worker-api"; and, in its
 *                head, Pause team · Message the team… · Close….
 *   Team ›       Pause team (or Resume team) · Message the team… · The
 *                team's result · Close the team…, on the rail row's menu
 *                and the tile's ⋯.
 *   Close        "Close orchestrator, and its 3 workers?" with two buttons
 *                that say what they do: Close the lead only / Close the lead
 *                and its 3 workers. Neither is Enter's target: with a worker
 *                still working, closing the team is a click or Tab, never a
 *                fast Enter.
 *
 * Every act is the app's one way to do it: Pause team pauses each working
 * member at the end of its turn on the server (`POST …/team/pause`,
 * core.team_ops over core.unattended's turn-end pause); Close the team is
 * the selection bar's closeMany — the rows go at the click, one request
 * (`POST …/team/close`), one toast whose Undo reopens every one of them;
 * Message the team… selects the lead and its workers and opens the
 * selection bar's message line. A worker this computer leaves alone (on
 * another computer, being moved, switching accounts) is named, with why.
 *
 * A guest link never sees the acts (the server refuses them too), and an
 * answer-only phone does not reach these routes at all. */

import { useEffect, useState, useSyncExternalStore } from "react";
import { useQuery } from "@tanstack/react-query";
import { create } from "zustand";
import { ApiError, instApi } from "../../api/client";
import type { Instance } from "../../api/types";
import { Icon } from "../../icons";
import { errMsg } from "../../lib/format";
import { errorPop } from "../../lib/errorPop";
import { openNeedsYouAt } from "../../lib/desktopNotify";
import { useOneList } from "../../lib/oneList";
import type { MenuItem as SessionItem, SessionMenuModel } from "../../lib/sessionMenu";
import {
  instances,
  liveWorkersOf,
  selectSession,
  setTeamCloseAsk,
  subscribeTeamCloseAsk,
  teamCloseAsk,
  closeSession,
  type EndManyResult,
} from "../../lib/sessionActions";
import { toast } from "../../lib/toast";
import { displayName, useUi } from "../../state/store";
import { queryClient, refreshInstances, useConfig, useInstances } from "../../state/queries";
import { STATES, actionWord, stateWord } from "../../words";
import { closeMany, closeRisks, useSelectionPanel } from "../sidebar/SelectionBar";
import { chipStateOf, teamChips, workerState } from "../sidebar/TeamChips";
import { Button } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import type { MenuEntry } from "../ui/Menu";
import "./TeamTab.css";

// ---- what the server says about a team ------------------------------------------

export interface TeamFile {
  path: string;
  added: number;
  removed: number;
}

export interface TeamWorker {
  title: string;
  state: string;
  report: { status: string; summary: string; ts: number } | null;
  files: TeamFile[];
  paused: boolean;
}

export interface TeamChange extends TeamFile {
  by: string[];
  shared?: boolean;
}

export interface TeamLeft {
  title: string;
  why: string;
  computer?: string;
}

export interface TeamView {
  lead: string;
  lead_state?: string;
  workers: TeamWorker[];
  left: TeamLeft[];
  changes: TeamChange[];
  pausing: string[];
  paused: string[];
}

/** The tab's whole answer (`GET …/team`); `light` leaves the files out. */
export function fetchTeam(lead: string, light = false): Promise<TeamView> {
  return instApi<TeamView>(lead, "/team" + (light ? "?light=1" : ""));
}

// ---- words ------------------------------------------------------------------------

const workersWord = (n: number) => n + (n === 1 ? " worker" : " workers");

/** "changed by worker-ui and worker-api" (SPEC §5.2.2); "" for one. */
export function changedByWords(by: readonly string[], nameOf: (t: string) => string = displayName): string {
  if (by.length < 2) return "";
  const names = by.map(nameOf);
  return "changed by " + names.slice(0, -1).join(", ") + " and " + names[names.length - 1];
}

/** "worker-api is on mac-mini, so it is left alone": one sentence per worker
 * this computer leaves alone. */
export function leftLine(left: readonly TeamLeft[], nameOf: (t: string) => string = displayName): string {
  return left.map((l) => nameOf(l.title) + " " + l.why).join(". ");
}

/** The close question's words (SPEC §5.2.2). `n` is the workers that close
 * with the lead. Pure. */
export function closeAskWords(leadName: string, n: number): {
  title: string;
  only: { label: string; sub: string };
  all: { label: string; sub: string };
} {
  const them = workersWord(n);
  return {
    title: "Close " + leadName + ", and its " + them + "?",
    only: {
      label: "Close the lead only",
      sub: "Its " + them + (n === 1 ? " keeps running as a session of its own" : " keep running as sessions of their own"),
    },
    all: {
      label: "Close the lead and its " + them,
      sub: (n === 1 ? "Both close" : "All " + (n + 1) + " close") + ". One Undo brings them back",
    },
  };
}

/** "It leads 1 that is working, 1 that waits": the workers by state, in the
 * chips' order, with the table's words. Pure. */
export function teamStatesLine(workers: readonly Instance[], stateOf: (w: Instance) => ReturnType<typeof workerState> = workerState): string {
  const chips = teamChips(workers, stateOf);
  if (!chips.length) return "";
  return chips.map((c) => c.titles.length + " " + stateWord(c.state).toLowerCase()).join(", ");
}

// ---- acting on the team -------------------------------------------------------------

/** Which members wait for their turn to end before they pause (from the last
 * answer of Pause team or the Team tab), so the menu can offer Resume team. */
export const useTeamPausing = create<{ pausing: Set<string>; set(lead: string, titles: readonly string[], members: readonly string[]): void }>((set, get) => ({
  pausing: new Set(),
  set: (_lead, titles, members) => {
    const next = new Set(get().pausing);
    for (const m of members) next.delete(m);
    for (const t of titles) next.add(t);
    set({ pausing: next });
  },
}));

function rowsNow(): Instance[] {
  return queryClient.getQueryData<Instance[]>(["instances"]) || [];
}

/** The lead and its open workers on this computer. */
export function teamTitles(lead: string, list: readonly Instance[] = rowsNow()): string[] {
  return [lead, ...liveWorkersOf(lead, list)];
}

const isGuest = () => !!(queryClient.getQueryData<{ guest?: unknown }>(["config"]) as { guest?: unknown } | undefined)?.guest;

/** Pause team: each working member pauses at the end of its turn. */
export async function pauseTeam(lead: string) {
  try {
    const r = await instApi<{ pausing: string[]; left: TeamLeft[]; not_working: string[]; failed: Array<{ title: string; why: string }> }>(
      lead,
      "/team/pause",
      { method: "POST" },
    );
    useTeamPausing.getState().set(lead, r.pausing || [], teamTitles(lead));
    const n = (r.pausing || []).length;
    const head = n
      ? (n === 1 ? displayName(r.pausing[0]) + " pauses" : n + " of the team pause") + " at the end of " + (n === 1 ? "its" : "their") + " turn. Nothing is lost"
      : "Nobody in the team is working: nothing to pause";
    const left = leftLine(r.left || []);
    toast(head + (left ? " · " + left : ""), { duration: left ? 8000 : undefined });
    if (r.failed?.length) errorPop("Pause failed for " + workersWord(r.failed.length), r.failed.map((f) => displayName(f.title) + " — " + f.why).join("; "));
  } catch (err) {
    errorPop("Pause team failed", errMsg(err));
  }
  void refreshInstances();
}

/** Resume team: waiting pauses are called off, the paused members start. */
export async function resumeTeam(lead: string) {
  try {
    const r = await instApi<{ resumed: string[]; kept_going: string[]; left: TeamLeft[]; failed: Array<{ title: string; why: string }> }>(
      lead,
      "/team/resume",
      { method: "POST" },
    );
    useTeamPausing.getState().set(lead, [], teamTitles(lead));
    const n = (r.resumed || []).length + (r.kept_going || []).length;
    toast(n ? "The team goes on: " + [...(r.resumed || []), ...(r.kept_going || [])].map(displayName).join(", ") : "Nobody in the team was paused");
    if (r.failed?.length) errorPop("Resume failed for " + workersWord(r.failed.length), r.failed.map((f) => displayName(f.title) + " — " + f.why).join("; "));
  } catch (err) {
    errorPop("Resume team failed", errMsg(err));
  }
  void refreshInstances();
}

/** Message the team…: the lead and its workers selected, and the selection
 * bar's message line open. */
export function messageTeam(lead: string) {
  const ui = useUi.getState();
  ui.setBulkMode(false);
  ui.setBulk(teamTitles(lead), true);
  useSelectionPanel.getState().set("message");
}

/** The team's result: the lead's Team tab (its reports and the team's
 * changes in one list). */
export function openTeamTab(lead: string) {
  selectSession(lead, { open: true });
  useUi.getState().setLastTab(lead, "thread");
}

interface TeamCloseAnswer {
  ended?: Array<{ title?: string }>;
  failed?: Record<string, string>;
  in_use?: Record<string, string[]>;
  left?: TeamLeft[];
  team?: string[];
}

/** Close the lead and its workers: one act, one Undo that reopens all of
 * them. Nothing is wiped: every worktree, branch and uncommitted file stays,
 * in Recently closed. */
export async function closeTeam(lead: string) {
  const titles = teamTitles(lead);
  let left: TeamLeft[] = [];
  await closeMany(titles, async (list): Promise<EndManyResult> => {
    const out: EndManyResult = { done: [], kept: 0, inUse: [], failed: [] };
    try {
      const r = await instApi<TeamCloseAnswer>(lead, "/team/close", { method: "POST" });
      for (const e of r.ended || []) if (e?.title) out.done.push(e.title);
      for (const [t, why] of Object.entries(r.failed || {})) out.failed.push({ title: t, why: String(why) });
      left = r.left || [];
      const said = new Set([...out.done, ...out.failed.map((f) => f.title)]);
      for (const t of list) if (!said.has(t)) out.failed.push({ title: t, why: (left.find((l) => l.title === t)?.why || "it was not closed") });
    } catch (err) {
      const why = err instanceof ApiError ? errMsg(err) : String(err);
      for (const t of list) out.failed.push({ title: t, why });
    }
    return out;
  });
  if (left.length) toast(leftLine(left), { duration: 8000 });
}

// ---- the lead's menu ----------------------------------------------------------------

/** The rows of "Team · 3 workers ›" (ui/Menu entries). Pure but for the
 * actions it wires. */
export function teamMenuEntries(
  lead: string,
  list: readonly Instance[],
  opts: { pausing?: ReadonlySet<string>; guest?: boolean; openTab?: () => void } = {},
): MenuEntry[] {
  const members = list.filter((i) => i.title === lead || (i.parent === lead && !i.pending));
  const working = members.filter((i) => workerState(i) === "working" && !opts.pausing?.has(i.title));
  const stopped = members.filter((i) => i.status === "paused" || opts.pausing?.has(i.title));
  const open = opts.openTab || (() => openTeamTab(lead));
  if (opts.guest) return [{ id: "team-open", label: "The team\u2019s result", icon: "diff", onSelect: open }];
  const out: MenuEntry[] = [
    {
      id: "team-pause",
      label: "Pause team",
      icon: "pause",
      sub: "Each one working stops at the end of its turn. Nothing is lost",
      disabled: working.length ? undefined : "nobody is working",
      onSelect: () => void pauseTeam(lead),
    },
  ];
  if (stopped.length)
    out.push({
      id: "team-resume",
      label: "Resume team",
      icon: "play",
      sub: (stopped.length === 1 ? "1 is paused" : stopped.length + " are paused") + " or about to pause",
      onSelect: () => void resumeTeam(lead),
    });
  out.push(
    { id: "team-message", label: "Message the team\u2026", icon: "send", onSelect: () => messageTeam(lead) },
    { id: "team-result", label: "The team\u2019s result", icon: "diff", onSelect: open },
    { kind: "group" },
    { id: "team-close", label: "Close the team\u2026", icon: "x", danger: true, onSelect: () => setTeamCloseAsk(lead) },
  );
  return out;
}

/** The rail row's menu with "Team · 3 workers ›" in its Session group (the
 * tile's ⋯ carries the same rows through lib/paneHeader `team`). */
export function withTeamItem(model: SessionMenuModel, inst: Partial<Instance>): SessionMenuModel {
  const lead = inst.title || "";
  if (!lead || inst.pending || lead.includes("::")) return model;
  const list = instances();
  const n = liveWorkersOf(lead, list).length;
  if (!n || !model.groups.length) return model;
  const item: SessionItem = {
    key: "team",
    label: "Team \u00b7 " + workersWord(n),
    icon: "flock",
    submenu: teamMenuEntries(lead, list, { pausing: useTeamPausing.getState().pausing, guest: isGuest() }),
    run: () => openTeamTab(lead),
  };
  const at = Math.max(0, model.groups.findIndex((g) => g.id === "session"));
  return {
    ...model,
    groups: model.groups.map((g, i) => (i === at && g.id !== "danger" ? { ...g, items: [...g.items, item] } : g)),
  };
}

// ---- the close question -----------------------------------------------------------

/** "Close orchestrator, and its 3 workers?" — mounted once per window; shown
 * while lib/sessionActions `teamCloseAsk()` names a lead. */
export function TeamCloseAsk() {
  const lead = useSyncExternalStore(subscribeTeamCloseAsk, teamCloseAsk, teamCloseAsk);
  if (!lead) return null;
  return <TeamCloseDialog key={lead} lead={lead} onDone={() => setTeamCloseAsk(null)} />;
}

export function TeamCloseDialog({ lead, onDone }: { lead: string; onDone(): void }) {
  const { data: list = [] } = useInstances();
  const workers = list.filter((i) => i.parent === lead && !i.pending);
  // The server's word on who is left alone (being moved, switching
  // accounts): asked once, light (no files).
  const [left, setLeft] = useState<TeamLeft[]>([]);
  useEffect(() => {
    let live = true;
    fetchTeam(lead, true)
      .then((v) => live && setLeft(v.left || []))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [lead]);
  const leftOut = new Set(left.map((l) => l.title));
  const closing = workers.filter((w) => !leftOut.has(w.title));
  const n = closing.length;
  const w = closeAskWords(displayName(lead), n);
  const states = teamStatesLine(workers);
  const leadRow = list.find((i) => i.title === lead);
  const risks = closeRisks([...(leadRow ? [leadRow] : []), ...closing]);
  return (
    <Dialog
      size="M"
      className="team-close"
      title={w.title}
      purpose={(states ? "Its workers: " + states + ". " : "") + "Branches always stay, and Recently closed brings any of them back."}
      onCancel={onDone}
    >
      {risks.length > 0 && (
        <ul className="team-close-risks">
          {risks.map((r) => (
            <li key={r}>{r}.</li>
          ))}
        </ul>
      )}
      {left.length > 0 && <p className="team-close-left">{leftLine(left)}.</p>}
      <div className="team-close-acts">
        <button
          type="button"
          className="team-close-btn"
          onClick={() => {
            onDone();
            void closeSession(lead, { leadOnly: true });
          }}
        >
          <Icon name="x" size={14} />
          <span className="team-close-label">{w.only.label}</span>
          <span className="team-close-sub">{w.only.sub}</span>
        </button>
        <button
          type="button"
          className="team-close-btn"
          onClick={() => {
            onDone();
            void closeTeam(lead);
          }}
        >
          <Icon name="flock" size={14} />
          <span className="team-close-label">{w.all.label}</span>
          <span className="team-close-sub">{w.all.sub}</span>
        </button>
      </div>
    </Dialog>
  );
}

// ---- the Team tab -----------------------------------------------------------------

const REPORT_MAX = 160;

function reportLine(r: TeamWorker["report"]): string {
  if (!r) return "";
  const s = r.summary.replace(/\s+/g, " ").trim();
  const head = "Reported " + r.status;
  if (!s) return head;
  return head + ": " + (s.length > REPORT_MAX ? s.slice(0, REPORT_MAX - 1).trimEnd() + "\u2026" : s);
}

export function TeamTab({ title, active }: { title: string; active: boolean }) {
  const { data: list = [] } = useInstances();
  const { data: config } = useConfig();
  const guest = !!config?.guest;
  const oneList = useOneList();
  const workers = list.filter((i) => i.parent === title && !i.pending);
  // Re-read when a worker's files or state move (its diff stat, its row).
  const stamp = workers.map((w) => [w.title, w.status, w.activity, w.diff_stat?.files ?? "", w.last_report?.ts ?? ""].join(":")).join("|");
  const { data: view, isLoading, error } = useQuery({
    queryKey: ["team", title, stamp],
    queryFn: () => fetchTeam(title),
    enabled: active,
    staleTime: 3000,
    placeholderData: (prev) => prev,
  });
  useEffect(() => {
    if (view) useTeamPausing.getState().set(title, view.pausing || [], [title, ...view.workers.map((w) => w.title)]);
  }, [view, title]);
  const pausing = useTeamPausing((s) => s.pausing);
  const byTitle = new Map((view?.workers || []).map((w) => [w.title, w] as const));
  const cardOf = (t: string) => (oneList?.cards || []).find((c) => c.session?.title === t) || null;
  const states = teamStatesLine(workers);
  const working = [title, ...workers.map((w) => w.title)].some((t) => {
    const row = list.find((i) => i.title === t);
    return row && workerState(row) === "working" && !pausing.has(t);
  });
  const stopped = [title, ...workers.map((w) => w.title)].some((t) => pausing.has(t) || list.find((i) => i.title === t)?.status === "paused");
  const changes = view?.changes || [];
  const shared = changes.filter((c) => c.by.length > 1);
  const filesIn = new Set(changes.flatMap((c) => c.by)).size;

  return (
    <div className="team-tab" role="region" aria-label={"The team of " + displayName(title)}>
      <div className="team-head">
        <b>{workersWord(workers.length)}</b>
        {states && <span className="team-muted">{states}</span>}
        <span className="team-grow" />
        {!guest && (
          <>
            {stopped && !working ? (
              <Button size="sm" icon="play" onClick={() => void resumeTeam(title)} title="The paused ones start again">
                Resume team
              </Button>
            ) : (
              <Button size="sm" icon="pause" disabled={!working} onClick={() => void pauseTeam(title)} title={working ? "Each one working stops at the end of its turn. Nothing is lost" : "Nobody in the team is working"}>
                Pause team
              </Button>
            )}
            <Button size="sm" onClick={() => messageTeam(title)}>
              {"Message the team\u2026"}
            </Button>
            <Button size="sm" onClick={() => setTeamCloseAsk(title)} title="Close the lead, with or without its workers">
              {actionWord("close") + "\u2026"}
            </Button>
          </>
        )}
      </div>

      <ul className="team-list">
        {workers.map((w) => {
          const st = workerState(w);
          const tw = byTitle.get(w.title);
          const card = cardOf(w.title);
          const files = tw?.files.length ?? 0;
          const line = card ? card.headline : reportLine(tw?.report || null) || (w.last_prompt || w.task || "").split("\n")[0];
          return (
            <li key={w.title} className="team-row">
              <Icon name={STATES[chipStateOf(st)].icon} size={16} label={stateWord(st)} />
              <button type="button" className="team-name" onClick={() => selectSession(w.title, { open: true })} title={"Open " + displayName(w.title)}>
                {displayName(w.title)}
              </button>
              <span className="team-line" title={line}>
                {line}
              </span>
              <span className="team-muted team-files">{tw ? (files ? files + (files === 1 ? " file" : " files") : "no changes yet") : ""}</span>
              {card ? (
                <Button size="sm" onClick={() => openNeedsYouAt(w.title)}>
                  Open its card
                </Button>
              ) : (
                <span />
              )}
            </li>
          );
        })}
        {(view?.left || []).map((l) => (
          <li key={l.title} className="team-row team-row-left">
            <Icon name="device" size={16} />
            <span className="team-name-plain">{displayName(l.title)}</span>
            <span className="team-line">{l.why}</span>
            <span />
            <span />
          </li>
        ))}
      </ul>

      <div className="team-head team-head-changes">
        <b>The team&rsquo;s changes</b>
        <span className="team-muted">
          {view ? changes.length + (changes.length === 1 ? " file" : " files") + (filesIn ? " across " + filesIn + (filesIn === 1 ? " session" : " sessions") : "") : isLoading ? "Reading their changes\u2026" : ""}
        </span>
      </div>
      {error ? <p className="team-muted">{"Couldn\u2019t read the team\u2019s changes: " + errMsg(error)}</p> : null}
      <ul className="team-changes">
        {changes.map((c) => (
          <li key={c.path} className={"team-change" + (c.by.length > 1 ? " is-shared" : "")}>
            <span className="team-path" title={c.path}>
              {c.path}
            </span>
            {c.by.length > 1 ? (
              <span className="team-fact">
                <Icon name="merge" size={12} /> {changedByWords(c.by)}
              </span>
            ) : (
              <span className="team-muted">{displayName(c.by[0])}</span>
            )}
            <span className="team-muted team-count">
              +{c.added} &minus;{c.removed}
            </span>
          </li>
        ))}
      </ul>
      {shared.length > 0 && (
        <p className="team-muted team-note">
          {shared.length === 1 ? "1 file is changed by two of them." : shared.length + " files are changed by two of them."} Whichever lands second has to be redone on top of the first.
        </p>
      )}
    </div>
  );
}
