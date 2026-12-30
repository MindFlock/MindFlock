/** The pane's checks row (under its head, beside the verify row), shown
 * while the session has an open PR: how CI stands in one line, the one next
 * step on the branch, and two actions — Fix checks (the failed checks and
 * the end of each log, sent to the agent between turns) and Resolve
 * comments (the unresolved review threads, the same way). Watch switches
 * the PR watch: a one-line note to the agent between turns when CI
 * finishes, the PR conflicts, merges, closes or gets a review.
 *
 * "Checks" opens the rows: name, state, duration, link ↗; a failed GitHub
 * Actions job's row has Log, which shows the end of its log. Not a PR page:
 * no diff, no review composer — those stay on GitHub.
 *
 * What the line says and which buttons show is `checksStripView`
 * (lib/prChecks, pinned in tests). */

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type JSX } from "react";
import type { Instance } from "../../api/types";
import {
  checkGlyph,
  checksRefetchMs,
  checksRowShown,
  checksStripView,
  durationWord,
  fetchCheckLog,
  fetchPrChecks,
  fixChecks,
  resolveComments,
  setPrWatch,
  type CheckRow,
  type ChecksActionKey,
  type PrChecksDoc,
} from "../../lib/prChecks";
import { toast } from "../../lib/toast";
import "./PaneChecksStrip.css";
import { Icon } from "../../icons";
import { Mark } from "../Mark";
import { useUi } from "../../state/store";

type StripInst = Pick<Instance, "title"> & Partial<Pick<Instance, "stage" | "merge_state" | "pr_url">>;

function errText(err: unknown): string {
  return err instanceof Error ? err.message : String(err || "failed");
}

function LogTail({ title, row }: { title: string; row: CheckRow }): JSX.Element {
  const q = useQuery({
    queryKey: ["pr-check-log", title, row.id],
    queryFn: () => fetchCheckLog(title, row.id),
    staleTime: 300_000,
    retry: false,
  });
  if (q.isLoading) return <p className="pc-log-note">Reading the log…</p>;
  if (q.error) return <p className="pc-log-note">{errText(q.error)}</p>;
  const d = q.data;
  if (!d?.tail) return <p className="pc-log-note">{d?.error || "No log for this check."}</p>;
  return (
    <pre className="pc-log" aria-label={"The end of " + row.name + "'s log"}>
      {d.tail}
    </pre>
  );
}

function CheckRows({ title, doc }: { title: string; doc: PrChecksDoc }): JSX.Element {
  const [logOf, setLogOf] = useState<string>("");
  return (
    <ul className="pc-rows" aria-label="Checks">
      {doc.checks.map((r) => (
        <li key={r.id} className={"pc-check is-" + r.state}>
          <div className="pc-check-line">
            <span className="pc-check-glyph" aria-hidden="true">
              <Mark mark={checkGlyph(r.state)} />
            </span>
            <span className="pc-check-name" title={r.summary ? r.name + " — " + r.summary : r.name}>
              {r.name}
            </span>
            <span className="pc-check-state">{r.state === "failed" ? r.conclusion || "failed" : r.state}</span>
            <span className="pc-check-dur">{durationWord(r.seconds)}</span>
            {r.state === "failed" && r.job_id ? (
              <button
                type="button"
                className="btn btn-secondary pc-btn"
                aria-expanded={logOf === r.id}
                onClick={() => setLogOf(logOf === r.id ? "" : r.id)}
                title="The end of this job's log"
              >
                Log
              </button>
            ) : null}
            {r.url ? (
              <a className="pc-link" href={r.url} target="_blank" rel="noreferrer" title="Open on GitHub" aria-label="Open on GitHub">
                <Icon name="external" size={12} />
              </a>
            ) : null}
          </div>
          {logOf === r.id ? <LogTail title={title} row={r} /> : null}
        </li>
      ))}
      {(doc.comments?.threads || []).map((t, i) => (
        <li key={"t" + i} className="pc-thread">
          <div className="pc-check-line">
            <span className="pc-check-glyph" aria-hidden="true">
              <Icon name="k-review" size={12} />
            </span>
            <span className="pc-thread-text" title={t.text}>
              {t.author ? <b>{t.author}</b> : null}
              {t.author ? ": " : ""}
              {t.text}
            </span>
            {t.path ? (
              <button
                type="button"
                className="btn btn-secondary pc-btn pc-thread-open"
                title={"Open " + t.path + (t.line ? " at line " + t.line : "")}
                onClick={() => useUi.getState().openFile(title, t.path, t.line || undefined)}
              >
                {t.path.split("/").pop()}
                {t.line ? ":" + t.line : ""}
              </button>
            ) : null}
            {t.url ? (
              <a className="pc-link" href={t.url} target="_blank" rel="noreferrer" title="Open this thread on GitHub" aria-label="Open this thread on GitHub">
                <Icon name="external" size={12} />
              </a>
            ) : null}
          </div>
        </li>
      ))}
    </ul>
  );
}

export function PaneChecksStrip({ inst }: { inst: StripInst }): JSX.Element | null {
  const title = inst.title;
  const shown = checksRowShown(inst);
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState<ChecksActionKey | "">("");
  // The row's own verdict is in the key: when the session row says CI moved,
  // the checks are read again at once rather than at the next interval.
  const msChecks = String(inst.merge_state?.checks || "");
  const q = useQuery({
    queryKey: ["pr-checks", title, msChecks],
    queryFn: () => fetchPrChecks(title),
    enabled: shown,
    staleTime: 15_000,
    retry: false,
    refetchInterval: (query) => checksRefetchMs(query.state.data as PrChecksDoc | undefined),
  });
  if (!shown) return null;
  const doc = q.data;
  const view = checksStripView(doc, msChecks, open);

  const refresh = (d?: PrChecksDoc) => {
    if (d) qc.setQueryData(["pr-checks", title, msChecks], d);
    else void qc.invalidateQueries({ queryKey: ["pr-checks", title] });
  };

  const run = async (key: ChecksActionKey) => {
    if (key === "details") {
      setOpen(!open);
      return;
    }
    setBusy(key);
    try {
      if (key === "fix") {
        const r = await fixChecks(title);
        toast(
          "Fix checks: " + r.checks + " failed check" + (r.checks === 1 ? "" : "s") +
            (r.held ? " queued — its queue is paused" : " sent when its turn ends"),
        );
      } else if (key === "resolve") {
        const r = await resolveComments(title);
        toast(
          "Resolve comments: " + r.threads + " thread" + (r.threads === 1 ? "" : "s") +
            (r.held ? " queued — its queue is paused" : " sent when its turn ends"),
        );
      } else if (key === "watch") {
        const on = !!doc?.watch && doc.watch.mode !== "off";
        const w = await setPrWatch(title, on ? "off" : "standing");
        if (doc) refresh({ ...doc, watch: w });
        toast(on ? "Stopped watching the PR" : "Watching the PR: the agent hears about changes between its turns");
      }
      refresh();
    } catch (err) {
      toast(errText(err), { error: true });
    } finally {
      setBusy("");
    }
  };

  return (
    <div className={"pc-strip is-" + view.tone} role="group" aria-label="Pull request checks" data-no-drag onMouseDown={(e) => e.stopPropagation()}>
      <div className="pc-row">
        <span className="pc-glyph" aria-hidden="true">
          <Mark mark={view.glyph} />
        </span>
        <span className="pc-text" title={view.line} aria-live="polite">
          {view.line}
        </span>
        {view.next ? (
          <span className="pc-next" title={view.nextTitle}>
            {view.next}
          </span>
        ) : null}
        {view.actions.map((a) => (
          <button
            key={a.key}
            type="button"
            className={(a.primary ? "btn-primary" : "btn btn-secondary") + " pc-btn pc-" + a.key}
            title={a.title}
            disabled={!!busy}
            aria-busy={busy === a.key || undefined}
            aria-pressed={a.key === "watch" ? !!a.pressed : undefined}
            aria-expanded={a.key === "details" ? open : undefined}
            onClick={() => void run(a.key)}
          >
            {a.label}
          </button>
        ))}
      </div>
      {open && doc ? <CheckRows title={title} doc={doc} /> : null}
    </div>
  );
}
