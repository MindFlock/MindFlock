/** What Incoming keeps from 0.24 on its rows (T-166, SPEC §12.2):
 *
 *   Next up            at the top of Arrived (I3, 0.24's "Waiting to start"):
 *                      the first tickets, pull requests and issues that will
 *                      start by themselves, and a door to all of them.
 *   Start 3            on the pick bar: each ticked ticket starts through the
 *                      row's own Start (POST /api/tickets/start), one after
 *                      another, with one click. "Start together…" (one group:
 *                      Home's field, a card a ticket, one PR for all or each
 *                      its own, N at a time) stays under its ▾.
 *   Open on the tracker  under the row's Options, beside Combine….
 *   "Maya is on this"  a ticket a teammate holds asks once: Start anyway.
 *   More for this ticket…  in Start ▾ (I8): opens the row's repo, agent and
 *                      effort.
 *   Review this pull request  in a pull request's Start ▾ (I15): its review route.
 *
 * Menus are ui/Menu, buttons ui/Button; a question is confirmPop, a failure
 * errorPop. */

import { useRef, useState } from "react";
import { api } from "../../api/client";
import type { TicketClaimedBy } from "../../api/types";
import { Icon } from "../../icons";
import { confirmPop, errorPop } from "../../lib/errorPop";
import { toast } from "../../lib/toast";
import { refreshInstances, usePanelQuery } from "../../state/queries";
import { Button } from "../ui/Button";
import { Menu, useMenuTrigger, type MenuEntry } from "../ui/Menu";
import { collectQueued, type QueuedItem } from "./queue";
import { friendlyStartError } from "./vocab";
import { reviewOpenPr } from "./PrReviewAction";
import { prReviewSupported } from "../../lib/prReview";
import "./rowExtras.css";

// ---- Starting a ticket (the row's Start and Start 3 alike) ------------------

/** One ticket as a start needs it. */
export interface StartableTicket {
  source: string;
  source_label?: string;
  id: string;
  slug: string;
}

/** A start's choices for this ticket only (Start ▾, the row's Options). */
export interface TicketChoice {
  agent?: string;
  depth?: string;
  effort?: string;
  repo?: string;
  plan?: string;
}

/** POST /api/tickets/start's body: where it came from, the choices made for
 * this one, and, after "Start anyway", the owner's override of a claim. */
export function ticketStartBody(t: StartableTicket, c: TicketChoice = {}, override = false): Record<string, unknown> {
  return {
    source: t.source,
    id: t.id,
    // Where the start came from (the start's record, T-052).
    from: "incoming",
    ...(c.plan ? { plan: c.plan } : {}),
    ...(c.agent ? { agent: c.agent } : {}),
    ...(c.depth ? { depth: c.depth } : {}),
    ...(c.effort ? { effort: c.effort } : {}),
    ...(c.repo ? { repo: c.repo } : {}),
    ...(override ? { override_claim: true } : {}),
  };
}

export function postTicketStart(t: StartableTicket, c: TicketChoice = {}, override = false): Promise<{ title?: string }> {
  return api<{ title?: string }>("/api/tickets/start", { json: ticketStartBody(t, c, override) });
}

// ---- "Maya is on this · Start anyway" ----------------------------------------

/** The question's title: "sc-12: Maya is on this". */
export function claimTitle(slug: string, c: TicketClaimedBy): string {
  return slug + ": " + c.name + " is on this";
}

/** Ask once, on a neutral card: the tracker says a teammate is on it. Start
 * anyway starts it here (the ticket stays theirs on the tracker). */
export function askClaim(t: StartableTicket, c: TicketClaimedBy, again: () => Promise<{ title?: string }>, onStarted: () => void): void {
  const why = c.why === "label" ? "Their label is on it" : "It is assigned to them";
  confirmPop(
    claimTitle(t.slug, c),
    why + " on " + (t.source_label || t.source) + ". Start anyway starts it here; on the tracker it stays theirs.",
    [
      {
        label: "Start anyway",
        primary: true,
        title: "Start it here anyway; the ticket stays assigned to " + c.name,
        run: () =>
          void again().then(
            (ok) => {
              refreshInstances();
              onStarted();
              toast("Session " + (ok?.title || t.slug) + ": starting, see the sidebar");
            },
            (e) => errorPop("Start failed: " + t.slug, (e as Error).message || "error")
          ),
      },
    ],
    "Not now"
  );
}

/** A failure already put to the person on its own card: the row's Start
 * shows no "Start failed" card for it. */
export function asked(err: unknown): Error {
  const e = err instanceof Error ? err : new Error(String(err));
  (e as Error & { asked?: boolean }).asked = true;
  return e;
}

export function askedAlready(err: unknown): boolean {
  return !!(err as { asked?: boolean } | null)?.asked;
}

// ---- Start 3 -----------------------------------------------------------------

/** What Start 3 said when it was done: "Started 3 sessions: a, b, c". */
export function pickedStartedWords(titles: readonly string[]): string {
  const n = titles.length;
  return "Started " + n + (n === 1 ? " session" : " sessions") + ": " + titles.join(", ");
}

/** The pick bar's Start: "Start 3". */
export function startPickedLabel(n: number): string {
  return "Start " + n;
}

/** Starts each ticket in turn, through the same start as its row. Returns
 * what started, who is on which (asked once each), and what failed. */
export async function startEach<T extends StartableTicket>(
  items: readonly T[],
  claimedBy: (err: unknown) => TicketClaimedBy | null,
  post: (t: T) => Promise<{ title?: string }> = (t) => postTicketStart(t)
): Promise<{ titles: string[]; claimed: Array<{ t: T; c: TicketClaimedBy }>; failed: Array<{ t: T; msg: string }> }> {
  const titles: string[] = [];
  const claimed: Array<{ t: T; c: TicketClaimedBy }> = [];
  const failed: Array<{ t: T; msg: string }> = [];
  for (const t of items) {
    try {
      const r = await post(t);
      titles.push(r?.title || t.slug);
    } catch (err) {
      const c = claimedBy(err);
      if (c) claimed.push({ t, c });
      else failed.push({ t, msg: friendlyStartError(t.source_label || t.source, (err as Error).message || "") });
    }
  }
  return { titles, claimed, failed };
}

/** The pick bar's buttons: Start 3, and ▾ › Start together…. Pressed twice,
 * it starts them once (busy until every start has answered, and the server
 * refuses a ticket already in flight). */
export function StartPicked<T extends StartableTicket>({
  picked,
  claimedBy,
  onTogether,
  onDone,
}: {
  picked: readonly T[];
  claimedBy(err: unknown): TicketClaimedBy | null;
  /** Start together…: Home's field with a card a ticket, where one PR for
   * all and how many at a time are chosen. */
  onTogether(): void;
  /** Every start has answered: clear the picks, re-read the list. */
  onDone(): void;
}) {
  const [busy, setBusy] = useState(false);
  const going = useRef(false);
  const more = useMenuTrigger<HTMLButtonElement>();
  const n = picked.length;
  const go = async () => {
    if (going.current || !n) return;
    going.current = true;
    setBusy(true);
    try {
      const { titles, claimed, failed } = await startEach(picked, claimedBy);
      refreshInstances();
      if (titles.length) toast(pickedStartedWords(titles), { title: pickedStartedWords(titles) });
      for (const { t, msg } of failed) errorPop("Start failed: " + t.slug, msg);
      for (const { t, c } of claimed) askClaim(t, c, () => postTicketStart(t, {}, true), onDone);
      onDone();
    } finally {
      going.current = false;
      setBusy(false);
    }
  };
  const entries: MenuEntry[] = [
    { id: "together", label: "Start together…", sub: "one group; pick one PR for all and how many at a time in Home", icon: "queue", onSelect: onTogether },
  ];
  return (
    <span className="ik-split" role="group" aria-label={"Start the " + n + " picked"}>
      <Button size="sm" variant="primary" id="tk-start-picked" disabled={busy} onClick={() => void go()} title={"Start a session for each of the " + n + " picked, as their rows' Start would"}>
        {busy ? "Starting…" : startPickedLabel(n)}
      </Button>
      <Button size="sm" variant="primary" icon="chev-d" id="tk-start-picked-more" aria-label="More ways to start the picked" disabled={busy} {...more.triggerProps} />
      {more.open && <Menu {...more.menuProps} label="Start the picked" align="end" entries={entries} />}
    </span>
  );
}

// ---- Open on the tracker -----------------------------------------------------

export function TrackerLink({ url, where }: { url?: string; where: string }) {
  if (!url) return null;
  return (
    <a className="linklike ik-tracker-link" href={url} target="_blank" rel="noopener noreferrer" title={"Open it on " + where}>
      <Icon name="external" size={12} /> Open on the tracker
    </a>
  );
}

// ---- Start ▾'s extra rows ------------------------------------------------------

/** "More for this ticket…": the row's repo, agent and effort for this start. */
export function moreEntry(openOptions: () => void, what = "ticket"): MenuEntry {
  return { id: "more", label: "More for this " + what + "…", detail: "repo, agent, effort", icon: "gear", onSelect: openOptions };
}

/** A pull request's Start ▾: Review this pull request (its review route, when this
 * computer can run one) and More for this pull request…. */
export function prStartEntries(prUrl: string | undefined, openOptions: () => void): MenuEntry[] {
  const out: MenuEntry[] = [];
  if (prUrl && prReviewSupported())
    out.push({ id: "review", label: "Review this pull request", detail: "your review route", icon: "k-review", onSelect: () => void reviewOpenPr(prUrl) });
  out.push(moreEntry(openOptions, "pull request"));
  return out;
}

// ---- Next up -------------------------------------------------------------------

/** How many Next up shows before "All N…". */
export const NEXT_UP_SHOWN = 3;

/** The first few that will start by themselves, in the order they start. */
export function nextUpOf(items: readonly QueuedItem[]): QueuedItem[] {
  return items.slice(0, NEXT_UP_SHOWN);
}

/** Next up's words beside its name: what happens to them, now. */
export function nextUpNote(autoOn: boolean): string {
  return autoOn ? "start by themselves, in this order" : "wait for auto-start, in this order";
}

export function NextUp({ onAll, sourceName = (id) => id, autoOn = true }: { onAll(): void; sourceName?(id: string): string; autoOn?: boolean }) {
  const tickets = usePanelQuery<{ tickets?: unknown[]; stale?: boolean }>("tickets");
  const prs = usePanelQuery<{ prs?: unknown[]; stale?: boolean }>("github-prs");
  const issues = usePanelQuery<{ issues?: unknown[]; stale?: boolean }>("github-issues");
  const all = collectQueued({
    tickets: (tickets.data ?? null) as never,
    prs: (prs.data ?? null) as never,
    issues: (issues.data ?? null) as never,
  });
  if (!all.length) return null;
  const shown = nextUpOf(all);
  return (
    <section className="ik-nextup" id="intake-next-up" aria-label="Next up">
      <div className="ik-nextup-head">
        <span className="ik-nextup-label">Next up</span>
        <span className="muted">{nextUpNote(autoOn)}</span>
        <span className="nw-grow" />
        <button type="button" className="linklike" id="intake-next-up-all" onClick={onAll}>
          {all.length > shown.length ? "All " + all.length + "…" : "Auto-start…"}
        </button>
      </div>
      <ol className="ik-nextup-rows">
        {shown.map((it) => (
          <li key={it.key} className="ik-nextup-row">
            <Icon name="queue" size={12} />
            <a className="pr-open-ref" href={it.url || "#"} target="_blank" rel="noopener noreferrer">
              {it.reference}
            </a>
            <span className="ik-nextup-title">{it.title}</span>
            <span className="muted ik-nextup-group">{it.target.kind === "tickets" ? sourceName(it.target.source) : it.group}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}
