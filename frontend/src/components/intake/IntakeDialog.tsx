/** The Intake dialog — where sessions come from.
 *
 * Ticketing, PR review and issue handling used to be three screens in Settings.
 * They don't belong there: Settings is where you configure the app once and
 * forget it, while these three are somewhere you *visit* — you come to see what
 * came in, start something by hand, or switch a queue off. Sitting in the same left
 * nav as Appearance and System logs, they were both hard to find and mixed in
 * with things that never change.
 *
 * So they get their own top-bar entry, and inside it a tab strip with live
 * counts, because "how much is waiting" is the question the surface exists to
 * answer and you should not have to open a tab to find out.
 *
 * Each tab has the same anatomy — switch, grouped work list whose source
 * headings are where each source is edited, "+ Add source" in the head —
 * built from ./kit.tsx. The three legacy Settings screen keys still route here
 * (see SettingsDialog), so every old deep link lands on the right tab.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { useUi } from "../../state/store";
import { DialogHead, DialogTabs, Modal } from "../Modal";
import { AddFlowOpenCtx } from "./kit";
import {
  prefetchIntakeMeta,
  prefetchIntakePanels,
  useEpicsQuery,
  usePanelQuery,
  useTicketingSources,
} from "../../state/queries";
import { SettingsCtx, useSettingsModel } from "../settings/useSettings";
import { noteTouched } from "../settings/savedCue";
import { countInBuckets, loadMineOnly, loadShownBuckets, visibleBuckets } from "./buckets";
import { TicketsTab } from "./TicketsTab";
import { EpicsTab } from "./EpicsTab";
import { epicsToStart } from "./epics";
import { PullRequestsTab } from "./PullRequestsTab";
import { IssuesTab } from "./IssuesTab";
import { QueueTab } from "./QueueTab";
import { collectQueued, isQueued } from "./queue";
import { kindsText, useIntakeSwitches } from "./switches";
import type { RepoUse } from "./repoUses";
import type { DraftStash } from "./addDraft";
import { nextScheduledText, useScheduledTemplates } from "./ScheduledTemplates";
import { TourButton } from "../onboarding/TourButton";
import { useAutoTour } from "../onboarding/useAutoTour";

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

export const TAB_KEYS: IntakeTabKey[] = ["tickets", "epics", "prs", "issues", "autostart"];

/** Legacy Settings screen keys → the tab that took over from them. Kept so a
 * deep link recorded anywhere (a palette entry, a sidebar button, the welcome
 * tour, the server's `settings_screen` on a Connections card) keeps working. */
export const LEGACY_SCREEN_TABS: Record<string, IntakeTabKey> = {
  ticketing: "tickets",
  repo: "prs",
  issues: "issues",
};

const TABS: Array<{
  key: IntakeTabKey;
  label: string;
  /** The caps this tab's content needs, as capsGate.css matches them. */
  caps?: string;
  /** Legacy DOM id kept for addon CSS that targeted the old screen. */
  legacyId?: string;
  el: (p: TabProps) => React.ReactNode;
}> = [
  { key: "tickets", label: "Tickets", el: (p) => <TicketsTab {...p} /> },
  // Right after Tickets: epics come from the same sources (Shortcut's), and
  // which of them auto-start is set on those sources' cards there.
  { key: "epics", label: "Epics", el: (p) => <EpicsTab {...p} /> },
  // Git only: PR comments and issues run on their own switches and their own
  // GitHub sign-in — the pipeline boots for them with no ticket source at all —
  // so they are not locked behind connecting a tracker.
  {
    key: "prs",
    label: "GitHub PRs",
    caps: "git",
    legacyId: "pr-review-block",
    el: (p) => <PullRequestsTab {...p} />,
  },
  {
    key: "issues",
    label: "GitHub issues",
    caps: "git",
    legacyId: "git-issues-block",
    el: (p) => <IssuesTab {...p} />,
  },
  // Last, and not the landing tab: the three tabs before it are where you set a
  // source up, and this one only has anything to say once one of them is
  // working. Its badge carries the answer anyway, which is the point of the
  // counts being on the strip.
  //
  // "Auto-start" rather than "Queue": a queue of what, and queued behind what?
  // The rows are here precisely because the automations would take them on their
  // own, and the label should say that — including when the switch is off, where
  // the tab's job is to show exactly what would go the moment you turn it on.
  { key: "autostart", label: "Auto-start", el: (p) => <QueueTab {...p} /> },
];

/** The Auto-start tab's badge: how many will start on their own — or, when
 * none will (auto-start off), how many are waiting, in grey.
 *
 * Its own component because it needs all three panels, and because a hook call
 * cannot be conditional on which tab we are counting. Shares `collectQueued`
 * with the tab body, so the badge and the list can never disagree. */
function AutoStartCount({ on }: { on: boolean }) {
  const tickets = usePanelQuery<{ tickets?: unknown[]; stale?: boolean }>("tickets");
  const prs = usePanelQuery<{ prs?: unknown[]; stale?: boolean }>("github-prs");
  const issues = usePanelQuery<{ issues?: unknown[]; stale?: boolean }>("github-issues");
  const n = collectQueued({
    tickets: (tickets.data ?? null) as never,
    prs: (prs.data ?? null) as never,
    issues: (issues.data ?? null) as never,
  }).length;
  if (!n) return null;
  return (
    <span
      className={"ik-tab-count" + (on ? "" : " muted")}
      title={on ? n + " will start on their own" : n + " waiting — auto-start is off"}
    >
      {/* A word when it means something different from the other tabs'
          "ready to start" counts: these are waiting on a switch. */}
      {on ? n : n + " waiting"}
    </span>
  );
}

/** The count badge on a tab: how many rows there need you — the ones ready
 * to start (what auto-start would take), not every row the tab lists.
 *
 * Reads the same cached panel query the tab itself uses, so opening the dialog
 * costs one fan-out per panel either way — and, for tickets, applies the same
 * bucket filter the panel does, so a ticket in a hidden bucket isn't counted. */
function TabCount({ tab }: { tab: Exclude<IntakeTabKey, "autostart" | "epics"> }) {
  const key = tab === "tickets" ? "tickets" : tab === "prs" ? "github-prs" : "github-issues";
  const q = usePanelQuery<{
    tickets?: Array<{ bucket?: string; mine?: boolean; eligible?: boolean; has_session?: boolean }>;
    prs?: Array<{ eligible?: boolean; has_session?: boolean }>;
    issues?: Array<{ eligible?: boolean; has_session?: boolean }>;
    buckets?: string[];
    done_buckets?: string[];
    stale?: boolean;
  }>(key as "tickets" | "github-prs" | "github-issues");
  if (!q.data) return null;
  const n =
    tab === "tickets"
      ? countInBuckets(
          (q.data.tickets || []).filter(isQueued),
          visibleBuckets(q.data.buckets || [], q.data.done_buckets || [], loadShownBuckets()),
          loadMineOnly()
        )
      : (q.data.prs || q.data.issues || []).filter(isQueued).length;
  // No badge at all on zero: a "0" that turns into "12" a second later reads as
  // "nothing to do", which is the one thing this surface must not say when it
  // doesn't know yet. An unconfigured panel 502s and stays silent too.
  if (!n) return null;
  // The badge counts what auto-start would take, not every row listed — the
  // tooltip says which, so "2" over a list of 7 reads as meant (round 5).
  const listed =
    tab === "tickets"
      ? countInBuckets(
          q.data.tickets || [],
          visibleBuckets(q.data.buckets || [], q.data.done_buckets || [], loadShownBuckets()),
          loadMineOnly()
        )
      : (q.data.prs || q.data.issues || []).length;
  return (
    <span
      className="ik-tab-count"
      title={n + " ready to start — the ones auto-start would take" + (listed > n ? " (" + listed + " listed)" : "")}
    >
      {n}
    </span>
  );
}

/** The Epics tab's badge: the epics auto-start would take (eligible, no lead
 * yet) — same rule as the other tabs' counts, read from the same query the
 * tab lists, so the two can't disagree (`epicsToStart`, ./epics.ts). */
export function EpicsCount() {
  const q = useEpicsQuery();
  const n = epicsToStart(q.data?.epics).length;
  if (!n) return null;
  const listed = (q.data?.epics || []).length;
  return (
    <span
      className="ik-tab-count"
      title={n + " ready to start — the ones auto-start would take" + (listed > n ? " (" + listed + " listed)" : "")}
    >
      {n}
    </span>
  );
}

/** One line above the tabs saying what starts on its own right now: the
 * three switches (read the same way the Auto-start tab's switches and every
 * row chip read them — ./switches.ts) plus the next scheduled template. Its
 * link goes to the switches, on the Auto-start tab. Hidden until there is
 * something to say: on a first open the add flow is the one thing on screen. */
function AutoStartLine({
  ticketSources,
  gotoTab,
}: {
  ticketSources: number;
  gotoTab(key: IntakeTabKey): void;
}) {
  const p = useIntakeSwitches(ticketSources);
  const sched = useScheduledTemplates();
  const next = nextScheduledText(sched.templates, sched.status);
  if (!p.anyConfigured && !next) return null;
  const line = p.onKinds.length
    ? "Auto-start is on for " + kindsText(p.onKinds) + "."
    : p.anyConfigured
      ? "Auto-start is off everywhere."
      : "";
  return (
    <div className="ik-autostart-line" id="ik-autostart-row">
      <span className="ik-autostart-text" id="ik-autostart-status" role="status" aria-live="polite">
        {line}
        {next ? (
          <span className="ik-autostart-next">
            {line ? " " : ""}Next to start on its own: {next}.
          </span>
        ) : null}
      </span>
      {p.anyConfigured ? (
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
      ) : null}
    </div>
  );
}

/** Where Intake was when it last closed, so Alt+I (no target) returns there —
 * "Open session ›" closes the dialog, and coming back should not lose the tab. */
const lastPlace: { tab: IntakeTabKey } = { tab: "tickets" };

const panelId = (t: (typeof TABS)[number]) => t.legacyId || "intake-tabpanel-" + t.key;

/** The Auto-start badge, coloured by whether anything is switched on. */
function AutoStartOn() {
  const sources = useTicketingSources(true).data || [];
  const p = useIntakeSwitches(sources.length);
  return <AutoStartCount on={p.onKinds.length > 0} />;
}

/** The line under the title: what it is for, in plain words. In a simulated
 * A/B (Orla A/B, 20 personas; experiment E04 in the ux-lab report) the name
 * "Incoming work" with this line beat "Intake" 18-0 and "Intake" with a line
 * of its own 19-0. */
export const INTAKE_LEDE =
  "Connect where your tasks live (Jira, Linear, Shortcut, Asana or GitHub). New items can start an agent by themselves, or you start them by hand.";

/** `embedded`: drawn inside another dialog — no Modal of its own, no Close,
 * and its deep link comes in as `target` rather than from the store. Nothing
 * embeds it today: the top bar's Intake (Alt+I) opens it standalone on the
 * store's "intake". */
export function IntakeDialog({ embedded = false, target: embeddedTarget = null }: { embedded?: boolean; target?: string | null } = {}) {
  const storeOpen = useUi((s) => s.openDialog === "intake");
  const open = embedded || storeOpen;
  useAutoTour("intake", open);
  const storeTarget = useUi((s) => s.dialogTarget);
  const target = embedded ? embeddedTarget : storeTarget;
  const closeDialog = useUi((s) => s.closeDialog);
  const [tab, setTab] = useState<IntakeTabKey>("tickets");
  const [focus, setFocus] = useState("");
  const [adding, setAdding] = useState<AddIntent | null>(null);
  // How many add flows are on screen (kit AddFlowShell reports itself): the
  // Tickets tab opens one by itself while there is no source yet.
  const [wizards, setWizards] = useState(0);
  const onWizard = useCallback((open: boolean) => setWizards((n) => Math.max(0, n + (open ? 1 : -1))), []);
  const model = useSettingsModel(open);
  const savedSources = useTicketingSources(open).data || [];
  const draftStash = useRef<DraftStash | null>(null);

  // The target may be a tab key, one of the legacy Settings screen keys, or
  // either with a source after a colon (see parseIntakeTarget).
  useEffect(() => {
    if (!open) {
      setAdding(null);
      setFocus("");
      draftStash.current = null;
      return;
    }
    const t = target ? parseIntakeTarget(target) : { tab: lastPlace.tab, focus: "" };
    setTab(t.tab);
    setFocus(t.focus);
  }, [open, target]);
  useEffect(() => {
    lastPlace.tab = tab;
  }, [tab]);

  // The panels are normally already warm before this dialog exists (App's
  // useIntakeWarm), which is what makes an open land on a list rather than a
  // spinner. This is the fallback for the case that loop deliberately skips —
  // no ticketing source connected when the page loaded, then one gets
  // connected — plus a top-up for anything that went stale between warms.
  useEffect(() => {
    if (!open) return;
    prefetchIntakePanels();
    prefetchIntakeMeta();
  }, [open]);

  if (!open) return null;

  const switchTab = (key: IntakeTabKey, nextFocus = "") => {
    setTab(key);
    setFocus(nextFocus);
    setAdding(null);
  };
  /** "+ Add source": the flow opens at the FOOT of the tab that owns the kind
   * (the tab grows downward, nothing above it moves) and brings itself into
   * view (AddFlowShell). */
  const startAdd = (intent: AddIntent, on?: IntakeTabKey) => {
    if (on) setTab(on);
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
  // What the head button adds from each tab: the kind that tab shows.
  const addFrom = (): [AddIntent, IntakeTabKey] =>
    tab === "prs"
      ? [{ kind: "repo", uses: ["pr"] }, "prs"]
      : tab === "issues"
        ? [{ kind: "repo", uses: ["issue"] }, "issues"]
        : [{ kind: null }, "tickets"];
  const panel = (
      <AddFlowOpenCtx.Provider value={onWizard}>
        <div id="intake-panel">
          {/* The dialog frame's title row (Modal.tsx DialogHead): title, "?",
              then the primary "+ Add source" and Close. Under it, one line
              says what Incoming work is for (INTAKE_LEDE); the "?" tour goes deeper. */}
          <DialogHead
            title={embedded ? null : "Incoming work"}
            help={<TourButton tour="intake" />}
            actions={
              // ONE door for every kind of source — a tracker, or a
              // repository with its uses as ticks. Gone while an add flow is
              // open: the flow is that door, already open.
              !adding && wizards === 0 ? (
                <button
                  type="button"
                  id="intake-add-source"
                  className="btn-primary"
                  title="Connect a tracker, or watch a GitHub repository"
                  onClick={() => {
                    const [intent, on] = addFrom();
                    startAdd(intent, on);
                  }}
                >
                  + Add source
                </button>
              ) : null
            }
            onClose={embedded ? undefined : closeDialog}
            closeId="intake-close"
          />
          {!embedded && (
            <p className="ik-lede muted" id="intake-lede">
              {INTAKE_LEDE}
            </p>
          )}
          <AutoStartLine ticketSources={savedSources.length} gotoTab={switchTab} />
          <DialogTabs
            id="intake-tabs"
            label="Incoming work"
            idPrefix="intake"
            value={tab}
            onChange={(k) => switchTab(k as IntakeTabKey)}
            tabs={TABS.map((t) => ({
              key: t.key,
              id: "intake-tab-" + t.key,
              controls: panelId(t),
              label: (
                <>
                  {t.label}
                  {t.key === "autostart" ? (
                    <AutoStartOn />
                  ) : t.key === "epics" ? (
                    <EpicsCount />
                  ) : (
                    <TabCount tab={t.key as Exclude<IntakeTabKey, "autostart" | "epics">} />
                  )}
                </>
              ),
            }))}
          />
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
                // the rest get one so the tab can point at its panel.
                id={panelId(t)}
                data-caps-need={t.caps}
                role="tabpanel"
                aria-labelledby={"intake-tab-" + t.key}
              >
                {tab === t.key && t.el(props)}
              </section>
            ))}
          </div>
        </div>
      </AddFlowOpenCtx.Provider>
  );
  // Embedded, the host is the Modal.
  if (embedded) return <SettingsCtx.Provider value={model}>{panel}</SettingsCtx.Provider>;
  return (
    <SettingsCtx.Provider value={model}>
      <Modal id="intake-dialog" className="top-dialog" onClose={closeDialog}>
        {panel}
      </Modal>
    </SettingsCtx.Provider>
  );
}
