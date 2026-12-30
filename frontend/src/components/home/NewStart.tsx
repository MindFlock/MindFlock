/** + New's cards and Start, under a field with "New session" chosen: Home's
 * field and Ctrl+P draw the same block (lazy chunk, lazyPages.ts). The
 * field keeps the words; this reads the plan for them (POST /api/home/plan,
 * again as they change), shows a card a line, and starts what the cards
 * say (POST /api/home/start). The field's Enter calls the start `bind`
 * hands it. */

import { useEffect, useState, type ReactNode } from "react";
import { Button } from "../ui/Button";
import { putEntry, useHome } from "./useHome";
import { refusalWords } from "./homeActs";
import type { HomeComputer, HomeEntry } from "./homeApi";
import { baseName, fetchPlan, memoryLow, planButton, planStops, projectWaits, startPlan, withChanges, type PlanChange, type PlanChanges, type PlanItem } from "./newPlan";
import { PlanCard, PlanGroup, PlanOptions } from "./PlanCards";
import { GROUP_DEFAULT, groupShows, missingRefs, missingWords, runFor, ticketRefs, type GroupChoice } from "./groupPlan";
import { api } from "../../api/client";
import { useConfig } from "../../state/queries";
import { teamRunCaps } from "../../lib/laneActions";
import type { PreviewResponse } from "../../lib/runStart";
import { PlanKeep } from "./PlanKeep";
import type { PlanKeepKind } from "./keepPlan";
import "./home.css";

/** How long the field waits after a key before reading the plan again. */
export const PLAN_WAIT_MS = 250;

/** + New's plan for the field's words: read again as they change (the last
 * answer stays on screen meanwhile), with the person's changes kept by line. */
function usePlan(text: string, here: string | null, repoFirst: string) {
  const [items, setItems] = useState<PlanItem[] | null>(null);
  const [changes, setChanges] = useState<PlanChanges>({});
  const t = text.trim();
  useEffect(() => {
    if (!t) {
      setItems(null);
      return;
    }
    const ctl = new AbortController();
    const timer = setTimeout(() => {
      fetchPlan(t, here, ctl.signal).then(
        (p) => setItems(p.items),
        () => {
          /* off line or aborted: the last plan stays */
        }
      );
    }, PLAN_WAIT_MS);
    return () => {
      clearTimeout(timer);
      ctl.abort();
    };
  }, [t, here]);
  const change = (line: string, c: PlanChange) => setChanges((cur) => ({ ...cur, [line]: { ...cur[line], ...c } }));
  const reset = () => {
    setItems(null);
    setChanges({});
  };
  const first = repoFirst ? { path: repoFirst, name: baseName(repoFirst) } : null;
  return { items: items ? withChanges(items, changes, first) : null, change, reset };
}

/** The ticket IDs among the field's lines, read by the server (POST
 * /api/runs/preview, as New's list did) before Start: `missing` holds the
 * ones it couldn't find, `pending` while it hasn't answered for these
 * words. No IDs, no read. */
function useTicketCheck(text: string, repo: string, program: string) {
  const refs = ticketRefs(text);
  const key = refs.length ? text.trim() + "\u0000" + repo : "";
  const [read, setRead] = useState<{ key: string; preview: PreviewResponse | null; error: string } | null>(null);
  useEffect(() => {
    if (!key) return;
    const ctl = new AbortController();
    const timer = setTimeout(() => {
      api<PreviewResponse>("/api/runs/preview", { method: "POST", json: { text: text.trim(), repo_path: repo, program }, signal: ctl.signal }).then(
        (preview) => setRead({ key, preview, error: "" }),
        (e) => {
          if (!ctl.signal.aborted) setRead({ key, preview: null, error: refusalWords(e) });
        }
      );
    }, PLAN_WAIT_MS);
    return () => {
      clearTimeout(timer);
      ctl.abort();
    };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  const now = read && read.key === key ? read : null;
  return {
    refs,
    pending: !!key && !now,
    missing: now ? missingRefs(now.preview) : [],
    error: now?.error || "",
  };
}

export interface NewStartProps {
  text: string;
  here: string | null;
  /** The project + New was pressed for (oftenUsed, a project's menu). */
  repoFirst?: string;
  /** The foot's words, left of the buttons. */
  hint: ReactNode;
  /** Started (the entry is in Home's thread) or saved as ideas: the field
   * clears its words. */
  onDone: (entry?: HomeEntry) => void;
  /** Hands the field its Enter (null while nothing can start). */
  bind: (start: (() => void) | null) => void;
  /** Home's computers; read from Home's page when not given. */
  computers?: HomeComputer[];
  /** Open with one of Options' panels (Incoming › Scheduled's "+ Schedule
   * a task" opens Schedule it instead…); `n` tells two askings apart. */
  keepFirst?: { kind: PlanKeepKind; n: number } | null;
}

export function NewStart({ text, here, repoFirst = "", hint, onDone, bind, computers, keepFirst }: NewStartProps) {
  const page = useHome(false).data;
  const comps = computers || page?.host.computers || [];
  const plan = usePlan(text, here, repoFirst);
  // Several new lines are several sessions, one per line; or, asked, one
  // session with all of them as its task (New's choice, P19e): one card,
  // the first line's project, computer and agent.
  const [together, setTogether] = useState(false);
  const lines = plan.items;
  const several = !!lines && lines.length > 1 && lines.every((it) => it.action === "new");
  useEffect(() => {
    if (!several) setTogether(false);
  }, [several]);
  const items = lines && several && together ? [{ ...lines[0], line: text.trim() }] : lines;
  const [starting, setStarting] = useState(false);
  // Options' panel under the cards (Schedule it instead…, Save this
  // setup…, File it as a ticket…): while one is open, it holds the Enter.
  const [keep, setKeep] = useState<PlanKeepKind | null>(keepFirst?.kind || null);
  useEffect(() => {
    if (keepFirst) setKeep(keepFirst.kind);
  }, [keepFirst?.n]); // eslint-disable-line react-hooks/exhaustive-deps
  const [err, setErr] = useState<{ words: string; memory: boolean } | null>(null);
  const stops = items ? planStops(items) : [];
  const thisComputer = comps.find((c) => c.this_computer)?.name || "";
  const lone = items && items.length === 1 && items[0].action === "continue" ? items[0] : null;
  const waits = items ? projectWaits(items) : [];
  // Several new lines as one group: one PR for all or each its own, and
  // how many at once (quiet until there are several).
  const [group, setGroup] = useState<GroupChoice>(GROUP_DEFAULT);
  const grouped = groupShows(items, together);
  useEffect(() => {
    if (!grouped) setGroup(GROUP_DEFAULT);
  }, [grouped]);
  const togetherOk = teamRunCaps(useConfig().data?.caps).together;
  // Ticket IDs among the lines: Start waits until the server has found
  // every one ("SC-9 couldn't be found — remove it or fix the ID first").
  const tickets = useTicketCheck(text, items?.[0]?.repo?.path || "", items?.[0]?.agent || "");
  const ticketStop = tickets.missing.length ? missingWords(tickets.missing) : tickets.error;
  const can = !!text.trim() && !!items?.length && !starting && !stops.length && !waits.length && !tickets.pending && !ticketStop;

  const start = (anyway = false) => {
    if (!can || !items) return;
    setStarting(true);
    setErr(null);
    // "One session with all N lines" is one plain session, IDs and all.
    const run = together ? undefined : runFor(group, items.length, tickets.refs, grouped);
    startPlan(text.trim(), items, { start_anyway: anyway, ...(run ? { run } : {}) }).then(
      (entry) => {
        putEntry(entry);
        setStarting(false);
        plan.reset();
        onDone(entry);
      },
      (e) => {
        setStarting(false);
        const low = memoryLow(e);
        setErr({ words: low || refusalWords(e), memory: !!low });
      }
    );
  };
  useEffect(() => {
    if (keep) return;
    bind(can ? () => start() : null);
    return () => bind(null);
  });

  return (
    <>
      {items?.length ? (
        <div className="home-plans" aria-label="What starts">
          {items.map((it) => (
            <PlanCard key={it.line} item={it} computers={comps} thisComputer={thisComputer} lone={!!lone} change={(c) => plan.change(together && lines ? lines[0].line : it.line, c)} />
          ))}
        </div>
      ) : null}
      {grouped && items ? <PlanGroup n={items.length} choice={group} onChoice={setGroup} togetherOk={togetherOk} /> : null}
      {ticketStop ? (
        <div className="home-plan-stop" role="alert" id="home-ticket-stop">
          {ticketStop}
        </div>
      ) : null}
      {err ? (
        <div className="home-plan-stop" role="alert">
          {err.words}
          {err.memory ? (
            <Button size="sm" variant="quiet" onClick={() => start(true)}>
              Start anyway
            </Button>
          ) : null}
        </div>
      ) : null}
      {keep ? (
        <PlanKeep
          kind={keep}
          words={text}
          items={items}
          bind={bind}
          onClose={() => setKeep(null)}
          onScheduled={() => {
            setKeep(null);
            plan.reset();
            onDone();
          }}
        />
      ) : null}
      <div className="home-field-foot" hidden={keep === "schedule" || keep === "setup"}>
        <span className="home-hint">{waits.length ? "Pick a project first (or No project)" : hint}</span>
        <PlanOptions
          text={text}
          first={items?.[0] || null}
          several={(items?.length || 0) > 1}
          onKeep={setKeep}
          onSaved={() => {
            plan.reset();
            onDone();
          }}
        />
        {several && lines ? (
          <Button size="sm" variant="quiet" id="home-new-together" aria-pressed={together} onClick={() => setTogether((t) => !t)}>
            {together ? lines.length + " sessions, one per line" : "One session with all " + lines.length + " lines"}
          </Button>
        ) : null}
        {lone ? (
          <Button size="sm" variant="quiet" onClick={() => plan.change(lone.line, { action: "new" })}>
            Start a new one
          </Button>
        ) : null}
        <Button size="sm" variant="primary" disabled={!can} onClick={() => start()}>
          {starting ? "Starting…" : planButton(items || [{ action: "new" }])}
        </Button>
      </div>
    </>
  );
}
