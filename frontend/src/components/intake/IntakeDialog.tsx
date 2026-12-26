/** Incoming › Arrived: the Intake window's content, now the body of the
 * Incoming page (components/work/IncomingTab, SPEC §8.4.2, T-053).
 *
 * Ticketing, PR review and issue handling used to be three screens in
 * Settings, then a window of their own; they are somewhere you *visit* — you
 * come to see what came in, start something by hand, or switch a queue off —
 * so they are the first view of the loop Incoming › Routes › Needs you.
 *
 * A `ui/Segment` at the top: Tickets · Pull requests · Issues · Epics, each
 * with its count of new items (not started yet). Each kind has the same
 * anatomy — grouped work list whose source headings are where each source is
 * edited (a ticket source's heading also carries its route, "New stories take
 * [Ticket to merge ▾]", and the Auto-start switch), built from ./kit.tsx.
 * "+ Add source" in the head and "Connect another source" at the foot are one
 * door. Today's Auto-start tab moved onto the headings; its other controls
 * (the three switches, sessions at once, ticket session options, what will
 * start by itself) are behind the head's "Auto-start…" (an M dialog), so
 * nothing the window had is gone. "File a ticket…" (filing a new ticket into
 * a tracker; New's Ticket tab before T-051) is the Tickets head's.
 *
 * The three legacy Settings screen keys still route here (see SettingsPage),
 * so every old deep link lands on the right kind.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { AddFlowOpenCtx } from "./kit";
import {
  prefetchIntakeMeta,
  prefetchIntakePanels,
  useEpicsQuery,
  usePanelQuery,
  useTicketingCatalog,
  useTicketingSources,
} from "../../state/queries";
import { SettingsCtx, useSettingsModel } from "../settings/useSettings";
import { noteTouched } from "../settings/savedCue";
import { countInBuckets, loadMineOnly, loadShownBuckets, visibleBuckets } from "./buckets";
import { TicketsTab, sourceDisplayName } from "./TicketsTab";
import { EpicsTab } from "./EpicsTab";
import { epicsToStart } from "./epics";
import { PullRequestsTab } from "./PullRequestsTab";
import { IssuesTab } from "./IssuesTab";
import { QueueTab } from "./QueueTab";
import { NextUp } from "./RowExtras";
import { collectQueued } from "./queue";
import { kindsText, useIntakeSwitches } from "./switches";
import type { RepoUse } from "./repoUses";
import type { DraftStash } from "./addDraft";
import { Segment } from "../ui/Segment";
import { Dialog } from "../ui/Dialog";
import { NewTicketPane } from "../dialogs/NewTicketPane";
import { IncomingHead } from "../work/IncomingTab";

export type IntakeTabKey = "tickets" | "epics" | "prs" | "issues" | "autostart";

/** What "+ Add source" was asked to add: a tracker (optionally a provider
 * already picked — a tracker tile pressed on another tab hands over here), a
 * repository with its uses pre-ticked, or nothing yet (the tiles decide). */
export interface AddIntent {
  kind: "tracker" | "repo" | null;
  provider?: string;
  uses?: RepoUse[];
}

export interface TabProps {
  /** Switch tab; `focus` names a source (id) or repository (owner/name) whose
   * heading to bring into view with its editor open. */
  gotoTab(key: IntakeTabKey, focus?: string): void;
  /** The source or repository a deep link asked for ("" = none). */
  focus?: string;
  /** The add flow, when one is open on this tab. */
  adding: AddIntent | null;
  startAdd(intent: AddIntent, tab?: IntakeTabKey): void;
  endAdd(): void;
  /** The Tickets tab's unsaved "+ Add source" draft, kept here while another
   * tab is showing — switching tabs unmounts the tab, and used to drop what
   * was typed (a pasted token included). Cleared when the dialog closes. */
  draftStash?: { current: DraftStash | null };
}

/** A dialog target: a tab key, a legacy Settings screen key, or either with a
 * source after a colon — `tickets:jira` from Settings → Connections' "Open in
 * Intake", `prs:acme/api`. Unknown tabs fall back to Tickets. */
export function parseIntakeTarget(target: string | null | undefined): {
  tab: IntakeTabKey;
  focus: string;
} {
  const raw = (target || "").trim();
  const cut = raw.indexOf(":");
  const head = cut < 0 ? raw : raw.slice(0, cut);
  const focus = cut < 0 ? "" : raw.slice(cut + 1).trim();
  const wanted = (LEGACY_SCREEN_TABS[head] || head) as IntakeTabKey;
  const tab = TAB_KEYS.includes(wanted) ? wanted : "tickets";
  return { tab, focus };
}

export const TAB_KEYS: IntakeTabKey[] = ["tickets", "prs", "issues", "epics", "autostart"];

/** Legacy Settings screen keys → the tab that took over from them. Kept so a
 * deep link recorded anywhere (a palette entry, a sidebar button, the welcome
 * tour, the server's `settings_screen` on a Connections card) keeps working. */
export const LEGACY_SCREEN_TABS: Record<string, IntakeTabKey> = {
  ticketing: "tickets",
  repo: "prs",
  issues: "issues",
};

/** The Segment's kinds, in its order (SPEC §8.4.2): Tickets · Pull
 * requests · Issues · Epics. "autostart" stays a target (old links, "Turn
 * on" on a setup card): it opens the Auto-start dialog. */
const TABS: Array<{
  key: Exclude<IntakeTabKey, "autostart">;
  label: string;
  /** The caps this tab's content needs, as capsGate.css matches them. */
  caps?: string;
  /** Legacy DOM id kept for addon CSS that targeted the old screen. */
  legacyId?: string;
  el: (p: TabProps) => React.ReactNode;
}> = [
  { key: "tickets", label: "Tickets", el: (p) => <TicketsTab {...p} /> },
  // Git only: PR comments and issues run on their own switches and their own
  // GitHub sign-in — the pipeline boots for them with no ticket source at all —
  // so they are not locked behind connecting a tracker.
  {
    key: "prs",
    label: "Pull requests",
    caps: "git",
    legacyId: "pr-review-block",
    el: (p) => <PullRequestsTab {...p} />,
  },
  {
    key: "issues",
    label: "Issues",
    caps: "git",
    legacyId: "git-issues-block",
    el: (p) => <IssuesTab {...p} />,
  },
  // Epics come from the same sources as tickets (Shortcut's); which of them
  // auto-start is set on those sources' headings under Tickets.
  { key: "epics", label: "Epics", el: (p) => <EpicsTab {...p} /> },
];

type CountRow = { bucket?: string; mine?: boolean; has_session?: boolean };

/** New items per kind: the rows with no session yet (for tickets, in the
 * buckets the list shows, as the list filters them). Reads the same cached
 * panel queries the lists use, so a count and its list never disagree, and
 * says nothing (0) until it knows: a "0" that turns into "12" a second later
 * reads as "nothing to do". */
export function useIncomingCounts(): Record<Exclude<IntakeTabKey, "autostart">, number> {
  const tickets = usePanelQuery<{ tickets?: CountRow[]; buckets?: string[]; done_buckets?: string[]; stale?: boolean }>("tickets");
  const prs = usePanelQuery<{ prs?: CountRow[]; stale?: boolean }>("github-prs");
  const issues = usePanelQuery<{ issues?: CountRow[]; stale?: boolean }>("github-issues");
  const epics = useEpicsQuery();
  const t = tickets.data;
  const fresh = (r: CountRow) => !r.has_session;
  return {
    tickets: t
      ? countInBuckets(
          (t.tickets || []).filter(fresh),
          visibleBuckets(t.buckets || [], t.done_buckets || [], loadShownBuckets()),
          loadMineOnly()
        )
      : 0,
    prs: (prs.data?.prs || []).filter(fresh).length,
    issues: (issues.data?.issues || []).filter(fresh).length,
    epics: epicsToStart(epics.data?.epics).length,
  };
}

/** The Auto-start… button's count (today's Auto-start tab badge): how many
 * will start by themselves, or, with auto-start off, how many wait on a
 * switch. It shares `collectQueued` with the dialog's list (QueueTab), so the
 * count and the list can never disagree. */
function AutoStartCount() {
  const tickets = usePanelQuery<{ tickets?: unknown[]; stale?: boolean }>("tickets");
  const prs = usePanelQuery<{ prs?: unknown[]; stale?: boolean }>("github-prs");
  const issues = usePanelQuery<{ issues?: unknown[]; stale?: boolean }>("github-issues");
  const sources = useTicketingSources(true).data || [];
  const on = useIntakeSwitches(sources.length).onKinds.length > 0;
  const n = collectQueued({
    tickets: (tickets.data ?? null) as never,
    prs: (prs.data ?? null) as never,
    issues: (issues.data ?? null) as never,
  }).length;
  if (!n) return null;
  return (
    <span className={"ik-tab-count" + (on ? "" : " muted")} title={on ? n + " will start on their own" : n + " waiting: auto-start is off"}>
      {on ? n : n + " waiting"}
    </span>
  );
}

/** Arrived's count (the lower bar's "Arrived · 4", the page's "4 new"):
 * new tickets, pull requests and issues. */
export function useArrivedCount(): number {
  const c = useIncomingCounts();
  return c.tickets + c.prs + c.issues;
}

/** One line above the tabs saying what starts on its own right now: the
 * three switches (read the same way the Auto-start tab's switches and every
 * row chip read them — ./switches.ts). Its link goes to the switches, on the
 * Auto-start tab. Hidden until a source is set up: on a first open the add
 * flow is the one thing on screen. It used to add "Next to start on its own:
 * <a scheduled template>" — Schedule's answer, said here a second (and on
 * Auto-start a third) time; Auto-start's "N scheduled — Open Schedule ›" is
 * the one pointer to it now. */
function AutoStartLine({
  ticketSources,
  gotoTab,
}: {
  ticketSources: number;
  gotoTab(key: IntakeTabKey): void;
}) {
  const p = useIntakeSwitches(ticketSources);
  if (!p.anyConfigured) return null;
  const line = p.onKinds.length
    ? "Auto-start is on for " + kindsText(p.onKinds) + "."
    : p.anyConfigured
      ? "Auto-start is off everywhere."
      : "";
  return (
    <div className="ik-autostart-line" id="ik-autostart-row">
      <span className="ik-autostart-text" id="ik-autostart-status" role="status" aria-live="polite">
        {line}
      </span>
      <button
          type="button"
          id="ik-turn-on-btn"
          className="linklike"
          title="The switches for tickets, PR comments and new issues"
          onClick={() => gotoTab("autostart")}
        >
          {/* It opens the switches; it never turns anything on itself — a
              "Turn on ›" that only switched tabs read as a broken button. */}
          Auto-start switches ›
        </button>
    </div>
  );
}

/** Where Incoming was when it last closed, so Alt+I (no target) returns
 * there — "Open session ›" closes the page, and coming back should not lose
 * the kind. */
const lastPlace: { tab: Exclude<IntakeTabKey, "autostart"> } = { tab: "tickets" };

const panelId = (t: (typeof TABS)[number]) => t.legacyId || "intake-tabpanel-" + t.key;

/** The line under the title before anything is connected: what it is for,
 * in plain words. In a simulated A/B (Orla A/B, 20 personas; experiment E04
 * in the ux-lab report) the name "Incoming work" with this line beat
 * "Intake" 18-0 and "Intake" with a line of its own 19-0. */
export const INTAKE_LEDE =
  "Connect where your tasks live (Jira, Linear, Shortcut, Asana or GitHub). New items can start an agent by themselves, or you start them by hand.";

/** The line once a source is connected (SPEC §8.4.2). */
export const ARRIVED_LINE =
  "Work that arrived by itself. Each source starts its items on its route; what needs you then shows in Needs you.";

/** "Tickets 4": a kind and its count of new items (none at 0). */
export const kindLabel = (label: string, n: number) => (n > 0 ? label + " " + n : label);

/** Incoming › Arrived, the page's body. `target` is the store's: a kind, a
 * legacy Settings screen key, or either with a source after a colon. */
export function IntakeDialog({ target = null }: { target?: string | null } = {}) {
  const open = true;
  const [tab, setTab] = useState<Exclude<IntakeTabKey, "autostart">>("tickets");
  const [focus, setFocus] = useState("");
  const [adding, setAdding] = useState<AddIntent | null>(null);
  // Today's Auto-start tab, as an M dialog over the page.
  const [autoStart, setAutoStart] = useState(false);
  // "File a ticket…": New's Ticket tab before T-051, an M dialog here.
  const [filing, setFiling] = useState(false);
  // How many add flows are on screen (kit AddFlowShell reports itself): the
  // Tickets tab opens one by itself while there is no source yet.
  const [wizards, setWizards] = useState(0);
  const onWizard = useCallback((open: boolean) => setWizards((n) => Math.max(0, n + (open ? 1 : -1))), []);
  const model = useSettingsModel(open);
  const savedSources = useTicketingSources(open).data || [];
  // Next up names a ticket's source as the Auto-start list does, and says
  // whether they start by themselves now (the same switches).
  const autoOn = useIntakeSwitches(savedSources.length).onKinds.length > 0;
  const catalog = useTicketingCatalog(open).data || [];
  const sourceName = (id: string) => {
    const src = savedSources.find((x) => x.id === id);
    return src ? sourceDisplayName(src, catalog) : id;
  };
  // The Tickets tab's unsaved "+ Add source" draft, kept while another kind
  // shows; it goes with the page (its unmount drops this ref).
  const draftStash = useRef<DraftStash | null>(null);
  const counts = useIncomingCounts();

  // The target may be a kind, one of the legacy Settings screen keys, or
  // either with a source after a colon (see parseIntakeTarget). "autostart"
  // opens the Auto-start dialog over the kind the page was on.
  useEffect(() => {
    const t = target ? parseIntakeTarget(target) : { tab: lastPlace.tab as IntakeTabKey, focus: "" };
    if (t.tab === "autostart") {
      setTab(lastPlace.tab);
      setAutoStart(true);
    } else setTab(t.tab);
    setFocus(t.focus);
    setAdding(null);
  }, [target]);
  useEffect(() => {
    lastPlace.tab = tab;
  }, [tab]);
  useEffect(() => () => void (draftStash.current = null), []);

  // The panels are normally already warm before this page exists (App's
  // useIntakeWarm), which is what makes an open land on a list rather than a
  // spinner. This is the fallback for the case that loop deliberately skips —
  // no ticketing source connected when the page loaded, then one gets
  // connected — plus a top-up for anything that went stale between warms.
  useEffect(() => {
    prefetchIntakePanels();
    prefetchIntakeMeta();
  }, []);

  const switchTab = (key: IntakeTabKey, nextFocus = "") => {
    if (key === "autostart") {
      setAutoStart(true);
      return;
    }
    setAutoStart(false);
    setTab(key);
    setFocus(nextFocus);
    setAdding(null);
  };
  /** "+ Add source": the flow opens at the FOOT of the kind that owns it
   * (the list grows downward, nothing above it moves) and brings itself into
   * view (AddFlowShell). */
  const startAdd = (intent: AddIntent, on?: IntakeTabKey) => {
    if (on && on !== "autostart") setTab(on);
    setAutoStart(false);
    setFocus("");
    setAdding(intent);
  };
  const props: TabProps = {
    gotoTab: switchTab,
    focus,
    adding,
    startAdd,
    endAdd: () => setAdding(null),
    draftStash,
  };
  // What the add door adds from each kind: the kind that list shows.
  const addFrom = (): [AddIntent, IntakeTabKey] =>
    tab === "prs"
      ? [{ kind: "repo", uses: ["pr"] }, "prs"]
      : tab === "issues"
        ? [{ kind: "repo", uses: ["issue"] }, "issues"]
        : [{ kind: null }, "tickets"];
  const add = () => {
    const [intent, on] = addFrom();
    startAdd(intent, on);
  };
  const doorOpen = !adding && wizards === 0;
  const arrived = counts.tickets + counts.prs + counts.issues;
  const connected = savedSources.length > 0 || counts.prs + counts.issues > 0;
  return (
    <SettingsCtx.Provider value={model}>
      <AddFlowOpenCtx.Provider value={onWizard}>
        <div id="intake-panel" className="inc-body" aria-labelledby="incoming-title">
          {/* The page's title row: "Incoming", its count of new items, one
              line, and the page's buttons. "+ Add source" is ONE door for
              every kind of source — a tracker, or a repository with its uses
              as ticks — gone while an add flow is open (the flow is that
              door, already open). */}
          <IncomingHead
            pill={arrived > 0 ? arrived + " new" : undefined}
            line={connected ? ARRIVED_LINE : INTAKE_LEDE}
            actions={
              <>
                {tab === "tickets" && savedSources.length > 0 ? (
                  <button
                    type="button"
                    id="intake-file-ticket"
                    className="btn btn-ghost btn-sm"
                    title="Write a new ticket into one of your trackers"
                    onClick={() => setFiling(true)}
                  >
                    File a ticket…
                  </button>
                ) : null}
                <button
                  type="button"
                  id="intake-autostart-btn"
                  className="btn btn-ghost btn-sm"
                  title="What starts by itself: the switches for tickets, PR comments and issues, how many at once, and what is next"
                  onClick={() => setAutoStart(true)}
                >
                  Auto-start…
                  <AutoStartCount />
                </button>
                {doorOpen ? (
                  <button
                    type="button"
                    id="intake-add-source"
                    className="btn btn-secondary btn-sm"
                    title="Connect a tracker, or watch a GitHub repository"
                    onClick={add}
                  >
                    + Add source
                  </button>
                ) : null}
              </>
            }
          />
          <AutoStartLine ticketSources={savedSources.length} gotoTab={switchTab} />
          <NextUp onAll={() => setAutoStart(true)} sourceName={sourceName} autoOn={autoOn} />
          <div className="inc-seg" id="intake-tabs">
            <Segment
              label="Kinds of incoming work"
              value={tab}
              onChange={(k) => switchTab(k as IntakeTabKey)}
              options={TABS.map((t) => ({ value: t.key, id: "intake-tab-" + t.key, label: kindLabel(t.label, counts[t.key]) }))}
            />
          </div>
          {/* The last touched control, so a save marks it with the inline
              "Saved" cue the way Settings does (savedCue.ts). */}
          <div
            id="intake-body"
            onChangeCapture={(e) => noteTouched(e.target)}
            onBlurCapture={(e) => noteTouched(e.target)}
          >
            {TABS.map((t) => (
              <section
                key={t.key}
                className={"ik-panel" + (tab === t.key ? " active" : "")}
                data-intake-tab={t.key}
                // Two panels keep their legacy ids (addon CSS targets them);
                // the rest get one so the kind can point at its panel.
                id={panelId(t)}
                data-caps-need={t.caps}
                aria-labelledby={"intake-tab-" + t.key}
              >
                {tab === t.key && t.el(props)}
              </section>
            ))}
          </div>
          {doorOpen && connected ? (
            <div className="inc-connect">
              <button type="button" id="intake-connect-another" className="btn btn-ghost btn-sm" onClick={add}>
                + Connect another source
              </button>
              <span className="muted">GitHub issues, Jira, Linear, Shortcut, Asana</span>
            </div>
          ) : null}
        </div>
        {autoStart ? (
          <Dialog
            size="M"
            title="Auto-start"
            purpose="What starts by itself, how many at once, and what will start next."
            className="inc-autostart-dialog"
            onCancel={() => setAutoStart(false)}
          >
            <div id="intake-tabpanel-autostart" data-intake-tab="autostart">
              <QueueTab {...props} />
            </div>
          </Dialog>
        ) : null}
        {filing ? (
          <Dialog size="M" title="File a ticket" purpose="Say what it is; it is written into the tracker you pick." onCancel={() => setFiling(false)}>
            <NewTicketPane onClose={() => setFiling(false)} />
          </Dialog>
        ) : null}
      </AddFlowOpenCtx.Provider>
    </SettingsCtx.Provider>
  );
}
