/** The usage popover's "Scheduled jobs" table: each job that starts by
 * itself, how often it runs, what one run eats of the week on average, and
 * so what share of a week it eats at its current schedule (GET
 * /api/job-usage; lib/jobUsage has the words). Asked when the popover
 * opens; says nothing until it lands, and nothing when there are no jobs.
 * Its foot opens Incoming › Scheduled, where each job is a row with its
 * share of a 5-hour window per run (components/work/ScheduledTab). */

import { useEffect, useState } from "react";
import { fetchJobUsage, scheduledJobRows, type JobUsageList } from "../../lib/jobUsage";
import { useUi } from "../../state/store";

export function ScheduledJobsTable({ list }: { list: JobUsageList | null | undefined }) {
  const rows = scheduledJobRows(list);
  if (!rows.length) return null;
  return (
    <>
      <div className="usage-pop-head usage-jobs-head">Scheduled jobs</div>
      <table className="usage-pop-tbl usage-jobs">
        <thead>
          <tr>
            <td>Job</td>
            <td className="num">Runs</td>
            <td className="num" title="Average share of the weekly limit one run uses">Per run</td>
            <td className="num" title="Runs a week × the average per run">A week</td>
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              <td className="usage-jobs-name" title={r[0]}>
                {r[0]}
              </td>
              <td className="num">{r[1]}</td>
              <td className="num">{r[2]}</td>
              <td className="num">{r[3]}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="usage-pop-note">
        Measured on each run. “A week” is how much of your weekly limit the job uses at its current schedule.{" "}
        <button type="button" className="linklike" id="usage-jobs-open" onClick={() => useUi.getState().openDialogFor("intake", "scheduled")}>
          Open Incoming › Scheduled
        </button>
      </div>
    </>
  );
}

export function ScheduledJobs() {
  const [list, setList] = useState<JobUsageList | null>(null);
  useEffect(() => {
    let live = true;
    fetchJobUsage()
      .then((l) => live && setList(l))
      .catch(() => {});
    return () => {
      live = false;
    };
  }, []);
  return <ScheduledJobsTable list={list} />;
}
