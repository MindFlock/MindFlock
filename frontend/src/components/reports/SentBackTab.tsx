/** Reports › Sent back: the 0.24 Workflow report's Sent back card as its own
 * tab (SPEC §5.8): "3 of 14 sent back (21%)" this week against last, the
 * verdict and its advice, eight weekly bars, Most sent back, and "In your
 * words, when you sent work back". GET /api/workflow/sent-back
 * (core/rework.py), unchanged. */

import { useEffect } from "react";
import { Empty } from "../ui/Empty";
import { Loading } from "../ui/Loading";
import { Icon } from "../../icons";
import { Columns, ShareTrack } from "./charts";
import { SB_ADVICE, SB_INTRO, fmtDate, fmtWhen, pct, sbEmptyLine, sbNoteMeta, sbShare, sbVerdict, sentBackCsv, type SentBack } from "./reportsModel";
import { setReportCsv, useSentBack } from "./reportsData";

export function SentBackTab() {
  const q = useSentBack();
  const sb = q.data;
  useEffect(() => {
    if (sb) setReportCsv("sent-back", "sent-back", sentBackCsv(sb));
  }, [sb]);
  if (!sb && q.isLoading) return <Loading line="Reading your answers…" />;
  if (!sb) return <Empty title="Couldn't load Sent back" line={(q.error as Error)?.message || ""} action={{ label: "Try again", onClick: () => void q.refetch() }} />;
  return (
    <div className="rpt-tab" id="reports-sent-back">
      <SentBackBody sb={sb} />
    </div>
  );
}

/** The tab's body for one answer (pure, for the test and the sheet). */
export function SentBackBody({ sb }: { sb: SentBack }) {
  if (!sb.total || !sb.total.judged)
    return (
      <section className="rpt-card">
        <p className="rpt-muted">{SB_INTRO}</p>
        <p className="rpt-muted">{sbEmptyLine(sb)}</p>
      </section>
    );
  const verdict = sbVerdict(sb);
  const weeks = sb.weeks || [];
  // Zero-based, scaled to the worst week so a 10% week is still visible.
  const top = Math.max(0.05, ...weeks.map((w) => w.rate || 0));
  return (
    <>
      <section className="rpt-card rpt-sb-head">
        <div className="rpt-sb-now">
          <div className="rpt-sb-big">{sbShare(sb.current)}</div>
          <div className="rpt-muted">{"This week · last week " + sbShare(sb.previous)}</div>
          <p className="rpt-muted rpt-sb-intro">{SB_INTRO}</p>
        </div>
        <Columns
          className="rpt-sb-bars"
          label="Sent back, by week"
          cols={weeks.map((w, i) => {
            const now = i === weeks.length - 1;
            return {
              key: String(w.end),
              h: w.judged ? Math.max(w.rejected ? 4 : 1.5, (100 * (w.rate || 0)) / top) : 0,
              empty: !w.judged,
              faint: !w.enough,
              now,
              top: w.judged ? (w.enough ? pct(w.rate) : w.rejected + " of " + w.judged) : "–",
              bottom: now ? "Now" : fmtDate(w.end),
              title: (now ? "This week" : "Week ending " + fmtWhen(w.end).split(" ").slice(0, 2).join(" ")) + ": " + sbShare(w),
            };
          })}
        />
      </section>
      {(verdict || sb.advise) && (
        <section className="rpt-card">
          {verdict && <p className="rpt-sb-verdict">{verdict}</p>}
          {sb.advise && <p className="rpt-muted">{SB_ADVICE}</p>}
        </section>
      )}
      {(sb.repos || []).length > 0 && (
        <>
          <h3 className="rpt-h">Most sent back</h3>
          <section className="rpt-list">
            {sb.repos.map((r) => (
              <div key={r.repo} className="rpt-row rpt-sb-repo" title={r.repo}>
                <Icon name="folder" size={14} className="rpt-ic" />
                <span className="rpt-sb-name">{r.name || r.repo}</span>
                <ShareTrack share={r.judged ? r.rejected / r.judged : 0} label={r.rejected + " of " + r.judged + " sent back"} />
                <span className="rpt-num">
                  {r.judged ? pct(r.rejected / r.judged) : "–"}
                  <span className="rpt-muted">{" · " + r.rejected + " of " + r.judged}</span>
                </span>
              </div>
            ))}
          </section>
        </>
      )}
      {(sb.notes || []).length > 0 && (
        <>
          <h3 className="rpt-h">In your words, when you sent work back</h3>
          <section className="rpt-list">
            {sb.notes.map((n, i) => (
              <div key={i} className="rpt-row rpt-sb-note">
                <div className="rpt-sb-quote">{"“" + n.note + "”"}</div>
                <div className="rpt-muted">{sbNoteMeta(n)}</div>
              </div>
            ))}
          </section>
        </>
      )}
      <p className="rpt-foot">{"Counted from your answers in Needs you. A week needs " + (sb.min_sample || 5) + " answers before it gets a rate."}</p>
    </>
  );
}
