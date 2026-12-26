/** Where your plan went today (SPEC §9.4): one bar per pool, then the
 * places the work comes from, each a link: Your sessions · Ideas ·
 * Scheduled runs · Sending tasks.
 *
 * The server reports how much of each account's 5-hour window is used, not
 * which kind of work used it, so each bar is one part ("All work") until it
 * does; the links still open each place. */

import { AgentLogo } from "../../../ui/AgentLogo";
import { Card } from "../../../ui/Card";
import { PLAN_PLACES, type PlanWentView } from "./accountsModel";

export function PlanWent({ views }: { views: PlanWentView[] }) {
  return (
    <Card title="Where your plan went today" id="accounts-plan-went">
      <div className="acct-went">
        {views.length ? (
          views.map((v) => (
            <div className="acct-went-pool" key={v.agent} data-pool={v.agent}>
              <span className="acct-name">
                <AgentLogo agent={v.agent} size={14} decorative />
                {v.name} · 5-hour window
              </span>
              <span className="acct-went-bar" role="meter" aria-label={v.name + " 5-hour window used"} aria-valuemin={0} aria-valuemax={100} aria-valuenow={v.pct ?? undefined}>
                <span style={{ width: (v.pct ?? 0) + "%" }} />
              </span>
              <span className="acct-sub">All work · {v.line}</span>
            </div>
          ))
        ) : (
          <span className="acct-sub">No numbers yet. They show after a session's first turn on a plan.</span>
        )}
        <nav className="acct-went-places" aria-label="Where the work comes from">
          {PLAN_PLACES.map((p) => (
            <a key={p.key} href={p.href} data-place={p.key}>
              {p.label} ›
            </a>
          ))}
        </nav>
      </div>
    </Card>
  );
}
