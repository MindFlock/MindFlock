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
import { baseName, fetchPlan, memoryLow, planButton, planStops, startPlan, withChanges, type PlanChange, type PlanChanges, type PlanItem } from "./newPlan";
import { PlanCard, PlanOptions } from "./PlanCards";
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
}

export function NewStart({ text, here, repoFirst = "", hint, onDone, bind, computers }: NewStartProps) {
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
  const [err, setErr] = useState<{ words: string; memory: boolean } | null>(null);
  const stops = items ? planStops(items) : [];
  const thisComputer = comps.find((c) => c.this_computer)?.name || "";
  const lone = items && items.length === 1 && items[0].action === "continue" ? items[0] : null;
  const can = !!text.trim() && !!items?.length && !starting && !stops.length;

  const start = (anyway = false) => {
    if (!can || !items) return;
    setStarting(true);
    setErr(null);
    startPlan(text.trim(), items, { start_anyway: anyway }).then(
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
      <div className="home-field-foot">
        <span className="home-hint">{hint}</span>
        <PlanOptions
          text={text}
          first={items?.[0] || null}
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
