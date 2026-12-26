/** Reports › Couldn't do: the counts (SPEC §5.8). Four numbers by reason —
 * Unclear request · No way to check it · Model can't yet · Not sorted —
 * how many are fixable now, and the list with Mark done and Try again… on
 * each row (lib/couldntDo, GET /api/couldnt-do). Your list keeps the chores
 * (its Couldn't do tab, where an item is edited and sorted); this tab keeps
 * the counts. */

import { useEffect } from "react";
import { Button } from "../ui/Button";
import { Loading } from "../ui/Loading";
import { Empty } from "../ui/Empty";
import { useUi } from "../../state/store";
import { errMsg, firstLine, pathBasename } from "../../lib/format";
import { toast } from "../../lib/toast";
import { REASON_LABEL, fixableNote, markDone, triesLabel, tryAgain, useCouldntDo, type CouldntDoCounts, type CouldntDoItem } from "../../lib/couldntDo";
import { setReportCsv } from "./reportsData";

/** The project an item came from: its checkout's folder name. */
const project_of = (it: Pick<CouldntDoItem, "repo">) => (it.repo ? pathBasename(it.repo) : "");

const COUNTS: { key: keyof CouldntDoCounts; label: string }[] = [
  { key: "unclear", label: REASON_LABEL.unclear },
  { key: "no_check", label: REASON_LABEL.no_check },
  { key: "model_limit", label: REASON_LABEL.model_limit },
  { key: "unsorted", label: REASON_LABEL[""] },
];

/** "6 tasks agents couldn't do." (pure). */
export function couldntHead(n: number): string {
  return n === 1 ? "1 task an agent couldn't do." : n + " tasks agents couldn't do.";
}

export function CouldntDoTab() {
  const q = useCouldntDo();
  const items = q.data?.items ?? [];
  const counts = q.data?.counts;
  useEffect(() => {
    if (!q.data) return;
    setReportCsv("couldnt-do", "couldnt-do", [
      ["Task", "Reason", "Project", "Agent", "Model", "Tries", "Added"],
      ...items.map((it) => [firstLine(it.task), REASON_LABEL[it.reason], project_of(it), it.program, it.model, String(it.tries.length), new Date(it.created * 1000).toISOString()]),
    ]);
    // items is derived from q.data
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q.data]);
  if (q.isLoading) return <Loading line="Reading the list…" />;
  if (q.error) return <Empty title="Couldn't load the list" line={errMsg(q.error)} action={{ label: "Try again", onClick: () => void q.refetch() }} />;
  const fixable = fixableNote(counts);
  return (
    <div className="rpt-tab" id="reports-couldnt-do">
      <div className="rpt-kpis">
        {COUNTS.map((c) => (
          <div key={c.key} className="rpt-kpi">
            <div className="rpt-kpi-label">{c.label}</div>
            <div className="rpt-kpi-num">{counts ? counts[c.key] || 0 : 0}</div>
          </div>
        ))}
      </div>
      {!items.length ? (
        <p className="rpt-muted">Nothing here. Tasks an agent couldn’t finish land here — from a session’s menu (Couldn’t do this…) or a worker’s failed report.</p>
      ) : (
        <>
          <p className="rpt-lede-line">
            <b>{couldntHead(items.length)}</b> {fixable}
          </p>
          <section className="rpt-list">
            {items.map((it) => (
              <CouldntRow key={it.id} it={it} />
            ))}
          </section>
        </>
      )}
      <p className="rpt-foot">
        Change or sort an item in{" "}
        <button type="button" className="linklike rpt-inline-link" onClick={() => useUi.getState().openDecisions({ tab: "couldnt" })}>
          Your list › Couldn't do
        </button>
        .
      </p>
    </div>
  );
}

function CouldntRow({ it }: { it: CouldntDoItem }) {
  const fixable = it.reason === "unclear" || it.reason === "no_check";
  const tries = triesLabel(it.tries);
  const project = project_of(it);
  return (
    <div className="rpt-row rpt-cd-row">
      <div className="rpt-cd-main">
        <div className="rpt-strong">{firstLine(it.task)}</div>
        {it.what_went_wrong && <div className="rpt-muted rpt-cd-wrong">{firstLine(it.what_went_wrong)}</div>}
        <div className="rpt-cd-meta">
          <span className="rpt-tag">{REASON_LABEL[it.reason]}</span>
          {fixable && <span className="rpt-tag is-strong">Fixable now</span>}
          <span className="rpt-muted">{[project, tries || "not tried again yet"].filter(Boolean).join(" · ")}</span>
        </div>
      </div>
      <Button
        size="sm"
        variant="quiet"
        onClick={() =>
          void markDone(it.id).catch((e) => toast("Couldn't mark it done: " + errMsg(e)))
        }
      >
        Mark done
      </Button>
      <Button size="sm" onClick={() => tryAgain(it)}>
        Try again…
      </Button>
    </div>
  );
}
