/** One plain line on a scheduled job's card: how long its runs take and how
 * much of the usage limits each eats ("Usually 12 min · about 3% of the
 * 5-hour window · 0.6% of the week (last 8 runs)"), opening to its recent
 * runs. Props only (lib/jobUsage has the words). */

import { jobRunLine, jobUsageLine, sharedNote, type JobUsageSummary } from "../../lib/jobUsage";

export function JobUsageLine({ summary, now }: { summary: JobUsageSummary | null | undefined; now?: Date }) {
  const line = jobUsageLine(summary);
  const recent = summary?.recent || [];
  if (!recent.length)
    return (
      <div className="tpl-usage muted" title="How long a run takes and how much of your usage limits it uses, measured on each run">
        {line}
      </div>
    );
  const note = sharedNote(summary);
  return (
    <details className="tpl-usage tpl-history">
      <summary title="How long a run takes and how much of your usage limits it uses — open for each run">{line}</summary>
      <ul>
        {recent.map((r, i) => (
          <li key={r.id || i}>{jobRunLine(r, now)}</li>
        ))}
      </ul>
      {note && <div className="muted tpl-usage-note">{note}</div>}
    </details>
  );
}
