/** Ports the shared usage popover from 050-usage-cost.js (_ensureUsagePop /
 * _positionPop / openUsagePop / closeUsagePop / _usageTableEl / _usageNoteEl).
 * A body-mounted, fixed-position dropdown shared by every usage trigger
 * (per-session chips + the overall summary) so it never gets clipped by
 * pane/sidebar overflow. Positions below the anchor when there's room, else
 * above; clamped to the viewport. Closes on outside click, Escape, scroll
 * (capture) and resize — same as the vanilla document/window listeners. */

import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { queryClient, useInstances, useUsage } from "../../state/queries";
import { accountsAcross, acrossPopover, quietWords } from "../bars/items/usage/usageAcross";
import { rowsHere, useUsageSources } from "../bars/items/usage/useUsageSources";
import { useNow } from "../../lib/useNow";
import { fmtUsd } from "../../lib/format";
import { openSettings } from "../../lib/openSettings";
import { openReports } from "../reports/address";
import { fetchJobUsage, scheduledJobRows } from "../../lib/jobUsage";
import { AgentLogo } from "../ui/AgentLogo";
import type { BarPopoverFrame } from "../bars/registry";
import {
  ideasLine,
  shortAgent,
  switchesOf,
  todayLines,
  updatedWords,
  usagePopoverModel,
  usageUpdatedAt,
  type IdeasStatus,
  type UsageAgentView,
  type UsageAnswer,
  type UsageBar,
} from "../bars/items/usage/usageItemModel";
import { ScheduledJobsTable } from "./ScheduledJobs";
import {
  USAGE_NOTE,
  USAGE_NOTE_ACCOUNTS,
  USAGE_NOTE_PLAN,
  HISTORY_COLUMNS,
  USAGE_LABEL,
  historyRows,
  isPlanMode,
  openNowAgg,
  usageProviders,
  yearEstimateNote,
  type HistoryRow,
  type UsageAgg,
  type UsageRowData,
} from "./usageModel";
import "../bars/items/usage/usagePopover.css";

// The vanilla pop is a shared singleton — opening one usage dropdown closes
// any other. Triggers stopPropagation on their click (as vanilla does), so
// the outside-click listener can't do it; this module-level latch can.
let closeCurrent: (() => void) | null = null;

/** Whether Escape should put focus back on the opener: focus is in the pop,
 * on the opener, or nowhere (the body). Exported for tests. */
export function escapeRefocus(active: Element | null, pop: Element | null, anchor: Element): boolean {
  if (!active || active === anchor) return true;
  if (pop && pop.contains(active)) return true;
  return active.tagName === "BODY";
}

export interface UsagePopoverProps {
  anchor: HTMLElement;
  onClose: () => void;
  children: ReactNode;
  /** An extra class on the pop (one opened over a notice rides above it). */
  className?: string;
  /** Rise from the anchor (a button in a strip at the window's foot): the
   * pop's foot sits on the button, its left edge at the button's, at most
   * RISE_MAX of the window high (risePop). */
  rise?: boolean;
}

/** A rising pop is at most this share of the window high. */
export const RISE_MAX = 0.6;

/** Where a pop opened from a button at the window's foot goes (judge 5
 * daily 3: "See what's using it" opened at the far top-left): right above
 * the button, starting at its left edge, at most RISE_MAX of the window
 * high and scrolling inside past that. */
export function risePop(
  r: { top: number; left: number },
  h: number,
  w: number,
  vh: number,
  vw: number,
  gap = 4,
  margin = 8,
): { top: number; left: number; maxHeight: number } {
  const cap = Math.max(0, Math.min(r.top - gap - margin, Math.round(vh * RISE_MAX)));
  const shown = Math.min(h, cap);
  const left = Math.max(margin, Math.min(r.left, vw - w - margin));
  return { top: r.top - gap - shown, left, maxHeight: h > cap ? cap : 0 };
}

/** Whether a scroll event came from inside the popover (its own list). */
export function scrollIsInside(target: EventTarget | null, pop: { contains(n: Node): boolean } | null): boolean {
  // Only an element can be inside it: a window (resize) or the document
  // (a page scroll) never is.
  if (!pop || !target || typeof (target as Node).nodeType !== "number" || (target as Node).nodeType !== 1) return false;
  return pop.contains(target as Node);
}

/** Where a popover opens against its row: below when it fits, else on the
 * side with more room — above for a row at the window's foot (the Memory and
 * Usage rows), which used to open DOWN and fall off the screen. When neither
 * side fits it whole, it takes the bigger one and scrolls inside
 * (`maxHeight`); 0 means "no cap". */
export function placePop(
  r: { top: number; bottom: number },
  h: number,
  vh: number,
  gap = 4,
  margin = 8,
): { top: number; maxHeight: number } {
  const below = vh - margin - (r.bottom + gap);
  const above = r.top - gap - margin;
  if (h <= below) return { top: r.bottom + gap, maxHeight: 0 };
  if (h <= above) return { top: r.top - gap - h, maxHeight: 0 };
  if (above > below) return { top: margin, maxHeight: Math.max(0, above) };
  return { top: r.bottom + gap, maxHeight: Math.max(0, below) };
}

export function UsagePopover({ anchor, onClose, children, className, rise }: UsagePopoverProps) {
  const popRef = useRef<HTMLDivElement | null>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  // Enforce the one-popover-at-a-time invariant of the vanilla singleton.
  useEffect(() => {
    const close = () => onCloseRef.current();
    if (closeCurrent) closeCurrent();
    closeCurrent = close;
    return () => {
      if (closeCurrent === close) closeCurrent = null;
    };
  }, []);

  // Mirror the vanilla "pop-open" class on the anchor (caret emphasis).
  useEffect(() => {
    anchor.classList.add("pop-open");
    return () => anchor.classList.remove("pop-open");
  }, [anchor]);

  // Position after every render — content changes (period/tab clicks) resize
  // the pop, and vanilla re-ran _positionPop after each re-render too.
  useLayoutEffect(() => {
    const pop = popRef.current;
    if (!pop) return;
    const r = anchor.getBoundingClientRect();
    pop.style.maxHeight = "";
    if (rise) {
      const at = risePop(r, pop.scrollHeight, pop.offsetWidth, window.innerHeight, window.innerWidth);
      pop.style.top = at.top + "px";
      pop.style.left = at.left + "px";
      pop.style.maxHeight = at.maxHeight ? at.maxHeight + "px" : "";
      return;
    }
    const place = placePop(r, pop.scrollHeight, window.innerHeight);
    pop.style.top = place.top + "px";
    pop.style.maxHeight = place.maxHeight ? place.maxHeight + "px" : "";
    let left = r.right - pop.offsetWidth;
    const maxLeft = window.innerWidth - pop.offsetWidth - 8;
    if (left > maxLeft) left = maxLeft;
    if (left < 8) left = 8;
    pop.style.left = left + "px";
  });

  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      const t = e.target as Node | null;
      if (!t) return;
      if (popRef.current && popRef.current.contains(t)) return;
      if (anchor.contains(t)) return; // the anchor's own handler toggles
      onCloseRef.current();
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      // Claimed: the bulk bar's Escape (sidebar/BulkBar) skips a handled
      // key, so closing this doesn't also end select mode.
      e.preventDefault();
      // Focus in the pop (or on the opener, or nowhere) goes back to the
      // opener; focus somewhere else (a terminal) stays where it is.
      if (escapeRefocus(document.activeElement, popRef.current, anchor)) anchor.focus();
      onCloseRef.current();
    };
    // A scroll elsewhere (the rail, the page) moves the row out from under
    // the popover, so it closes — but never for a scroll INSIDE the popover:
    // a tall Memory list scrolls in place (it used to close on the first
    // wheel tick, 2026-12-14).
    const close = (e: Event) => {
      if (scrollIsInside(e.target, popRef.current)) return;
      onCloseRef.current();
    };
    document.addEventListener("click", onDocClick);
    document.addEventListener("keydown", onKey);
    window.addEventListener("scroll", close, true);
    window.addEventListener("resize", close);
    return () => {
      document.removeEventListener("click", onDocClick);
      document.removeEventListener("keydown", onKey);
      window.removeEventListener("scroll", close, true);
      window.removeEventListener("resize", close);
    };
  }, [anchor]);

  return createPortal(
    <div ref={popRef} className={"usage-pop" + (className ? " " + className : "")} style={{ top: 0, left: 0 }}>
      {children}
    </div>,
    document.body,
  );
}

/** [label, value] table (port of _usageTableEl). An optional third entry on a
 * row is an extra class on the value cell ("wrap" for prose rows). */
export function UsagePopTable({ rows }: { rows: UsageRowData[] }) {
  return (
    <table className="usage-pop-tbl">
      <tbody>
        {rows.map((r, i) => (
          <tr key={i}>
            <td>{r[0]}</td>
            <td className={"num" + (r[2] ? " " + r[2] : "")}>{r[1]}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Fine-print footer note (port of _usageNoteEl). */
export function UsagePopNote({ text }: { text: string }) {
  return <div className="usage-pop-note">{text}</div>;
}

// ---- the bottom bar's Usage popover (SPEC §5.5.1) ----------------------------
//
// Opens upward from the bottom bar's usage item (bars/items/usage). Head
// "Usage · updated 2 min ago" + Refresh; per agent its logo and name, then per
// account (the answer's `pools`, when the server sends them) or the agent's
// own reading as its one account: a 5-hour bar and a week bar, each ending in
// its reset time. Then one line from Ideas. Footer rows: What scheduled runs
// cost › and Usage history › open in place (Back returns), Accounts and
// switching… › opens Settings › Accounts.
//
// Opening asks `GET /api/usage?refresh=1`: only that reads each account's own
// meter (the plain 30 s poll never does). Until it answers, and when the
// answer has no per-account part, the plain poll's numbers are drawn.

export const USAGE_REFRESH_PATH = "/api/usage?refresh=1";
export const USAGE_REFRESH_KEY = ["usage", "refresh"] as const;

type UsageView = "main" | "history" | "scheduled";

/** The popover's own reading: `?refresh=1`, asked anew every time it opens
 * (that is when someone looks), never polled. */
export function usageRefreshQuery() {
  return {
    queryKey: USAGE_REFRESH_KEY,
    queryFn: () => api<UsageAnswer>(USAGE_REFRESH_PATH),
    staleTime: 0,
    gcTime: 60_000,
    refetchOnMount: "always" as const,
    refetchOnWindowFocus: false,
    retry: false,
  };
}

function UsageMeter({ bar }: { bar: UsageBar }) {
  const pct = bar.pct == null ? 0 : Math.max(0, Math.min(100, bar.pct));
  return (
    <div className="mf-usage-bar" data-hot={bar.hot || undefined}>
      <span className="mf-usage-bar-label">{bar.label}</span>
      <span
        className="mf-usage-meter"
        role="meter"
        aria-label={bar.label + " used"}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={bar.pct ?? undefined}
      >
        <span style={{ width: pct + "%" }} />
      </span>
      <span className="mf-usage-bar-text">{bar.text}</span>
    </div>
  );
}

/** The popover's main body: the agents, their accounts and bars, Today (the
 * switches that happened: "11:02 · 4 sessions continued on Work"), and the
 * Ideas line. Pure, so a test renders it. */
export function UsagePopoverBody({
  agents,
  ideas,
  today = [],
  quiet = "",
}: {
  agents: UsageAgentView[];
  ideas: string;
  today?: string[];
  /** "mac-mini isn't answering, …" under the accounts. */
  quiet?: string;
}) {
  if (!agents.length) {
    return <div className="mf-usage-empty">No agent has reported usage yet. It shows here after a session's first turn.</div>;
  }
  return (
    <div className="mf-usage-pop">
      <UsageAgents agents={agents} />
      {quiet && <div className="mf-usage-acct-note">{quiet}</div>}
      {today.length > 0 && (
        <section className="mf-usage-today" aria-label="Today">
          <div className="mf-usage-sec">Today</div>
          {today.map((line) => (
            <div key={line} className="mf-usage-today-line">
              {line}
            </div>
          ))}
        </section>
      )}
      {ideas && <div className="mf-usage-ideas">{ideas}</div>}
    </div>
  );
}

/** Each agent with its accounts and their bars. */
function UsageAgents({ agents }: { agents: UsageAgentView[] }) {
  return (
    <>
      {agents.map((a) => (
        <section key={a.agent} className="mf-usage-agent" aria-label={a.name}>
          <div className="mf-usage-agent-head">
            <AgentLogo agent={a.agent} size={22} decorative />
            <span className="mf-usage-agent-name">{a.name}</span>
            {a.line && <span className="mf-usage-agent-line">{a.line}</span>}
          </div>
          {a.accounts.map((acct) => (
            <div key={acct.key} className="mf-usage-acct">
              {(acct.name || acct.tag) && (
                <div className="mf-usage-acct-head">
                  {acct.position && <span className="mf-usage-acct-pos">{acct.position}</span>}
                  <span className="mf-usage-acct-name">{acct.name}</span>
                  {acct.tag && <span className="mf-usage-acct-tag">{acct.tag}</span>}
                </div>
              )}
              {acct.where && <div className="mf-usage-acct-note">{acct.where}</div>}
              {acct.bars.map((b) => (
                <UsageMeter key={b.label} bar={b} />
              ))}
              {acct.note && <div className="mf-usage-acct-note">{acct.note}</div>}
            </div>
          ))}
        </section>
      ))}
    </>
  );
}

/** Usage history: what each span cost and its four kinds of tokens, all
 * agents together (U2), then the last 24 hours by agent and by account.
 * `open`: what the sessions open now used (the Open now row). */
export function UsageHistoryBody({ usage, open = null }: { usage: UsageAnswer | null | undefined; open?: UsageAgg | null }) {
  const plan = isPlanMode(usage);
  const rows = historyRows(open, usage);
  const byAgent: UsageRowData[] = usageProviders(usage).map((p) => [shortAgent(p.name, p.label), "~" + fmtUsd(p.periods?.day?.cost || 0)]);
  // What each account spent in the last 24 hours (the old top-bar popover's
  // "By account" table, retired here): an agent with two or more accounts.
  const byAccount: UsageRowData[] = usageProviders(usage).flatMap((p) =>
    (p.accounts?.length || 0) > 1
      ? (p.accounts || []).map((a): UsageRowData => {
          const t = a.periods?.day;
          return [shortAgent(p.name, p.label) + " · " + (a.label || a.id), t ? "~" + fmtUsd(t.cost || 0) : "nothing yet"];
        })
      : [],
  );
  const note = yearEstimateNote("year", usage?.year_estimated_before);
  return (
    <div className="mf-usage-pop">
      <HistoryTable rows={rows} plan={plan} />
      {byAgent.length > 1 && (
        <>
          <div className="mf-usage-sec">Last 24 hours by agent</div>
          <UsagePopTable rows={byAgent} />
        </>
      )}
      {byAccount.length > 0 && (
        <>
          <div className="mf-usage-sec">Last 24 hours by account</div>
          <UsagePopTable rows={byAccount} />
          <UsagePopNote text={USAGE_NOTE_ACCOUNTS} />
        </>
      )}
      <UsagePopNote text={plan ? USAGE_NOTE_PLAN : USAGE_NOTE} />
      {note && <UsagePopNote text={note} />}
    </div>
  );
}

/** The spans × (cost and the four kinds of tokens). */
export function HistoryTable({ rows, plan }: { rows: HistoryRow[]; plan: boolean }) {
  return (
    <table className="usage-pop-tbl mf-usage-history">
      <thead>
        <tr>
          <th scope="col" aria-label="Span" />
          {HISTORY_COLUMNS.map((c, i) => (
            <th key={c} scope="col" className="num" title={i === 0 ? (plan ? USAGE_LABEL.planCost : USAGE_LABEL.cost) : HISTORY_TIPS[i - 1]}>
              {c}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.span}>
            <th scope="row">{r.span}</th>
            {r.cells ? (
              r.cells.map((v, i) => (
                <td key={i} className="num">
                  {v}
                </td>
              ))
            ) : (
              <td className="num mf-usage-history-none" colSpan={HISTORY_COLUMNS.length}>
                nothing yet
              </td>
            )}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Each kind's tooltip: its full name (usageModel USAGE_LABEL). */
const HISTORY_TIPS = [USAGE_LABEL.in, USAGE_LABEL.out, USAGE_LABEL.cacheRead, USAGE_LABEL.cacheWrite];

function ScheduledCostBody() {
  const q = useQuery({ queryKey: ["job-usage"], queryFn: fetchJobUsage, staleTime: 30_000, retry: false });
  if (q.isLoading) return <div className="mf-usage-empty">Reading…</div>;
  if (!scheduledJobRows(q.data).length) {
    return <div className="mf-usage-empty">Nothing runs on a schedule yet. A route or template with a schedule shows here with what each run costs.</div>;
  }
  return (
    <div className="mf-usage-pop">
      <ScheduledJobsTable list={q.data} />
    </div>
  );
}

/** The Usage popover's frame (registry `useFrame`): its head, footer and
 * body, sharing one view and one fresh reading. */
export function useUsagePopoverFrame({ close }: { close: () => void }): BarPopoverFrame {
  const [view, setView] = useState<UsageView>("main");
  const plain = useUsage().data as UsageAnswer | undefined;
  const rows = useInstances().data;
  const fresh = useQuery(usageRefreshQuery());
  const ideasQ = useQuery({
    queryKey: ["ideas", "usage-line"],
    queryFn: () => api<IdeasStatus>("/api/ideas"),
    staleTime: 30_000,
    retry: false,
  });
  const now = useNow(30_000) / 1000;
  // The fresh answer when it came and is sound; else the plain poll's.
  const usage = (fresh.data && Array.isArray(fresh.data.providers) ? fresh.data : null) ?? plain ?? null;
  const at = usageUpdatedAt(usage) ?? (fresh.dataUpdatedAt ? fresh.dataUpdatedAt / 1000 : null);
  // Every computer's accounts, each once (usageAcross.ts).
  const sources = useUsageSources(true, usage);
  const own = usagePopoverModel(usage, now, rowsHere(rows));
  const across = sources.length > 1 ? accountsAcross(sources, now) : [];
  const agents = across.length ? acrossPopover(across, own, now) : own;
  const quiet = quietWords(sources);
  const today = todayLines(switchesOf(usage ?? plain), now);
  const status = fresh.isFetching ? "updating…" : updatedWords(at, now);

  if (view !== "main") {
    return {
      title: view === "history" ? "Usage history" : "What scheduled runs cost",
      action: { icon: "chev-l", label: "Back to Usage", onClick: () => setView("main") },
      children: view === "history" ? <UsageHistoryBody usage={usage} open={openNowAgg(rows || [])} /> : <ScheduledCostBody />,
    };
  }
  return {
    status,
    action: { icon: "restart", label: "Refresh", onClick: () => (void fresh.refetch(), void queryClient.invalidateQueries({ queryKey: ["device-usage"] })) },
    footer: [
      // Reports › Usage: the Usage Optimizer, history and costs on one page.
      {
        id: "reports",
        label: "Am I using my plan well?",
        onSelect: () => {
          close();
          openReports("usage");
        },
      },
      { id: "scheduled", label: "What scheduled runs cost", keepOpen: true, onSelect: () => setView("scheduled") },
      { id: "history", label: "Usage history", keepOpen: true, onSelect: () => setView("history") },
      {
        id: "accounts",
        label: "Accounts and switching…",
        onSelect: () => {
          close();
          openSettings("accounts");
        },
      },
    ],
    children: <UsagePopoverBody agents={agents} ideas={ideasLine(ideasQ.data)} today={today} quiet={quiet} />,
  };
}
