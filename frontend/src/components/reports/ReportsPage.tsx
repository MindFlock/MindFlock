/** Reports (SPEC §5.8, OD-77): one page for "how is it going" — the main
 * view `reports`, `#reports/<tab>` (./address). One 1080 px column for
 * every tab: the title and its lede, the tabs with Export at their right,
 * then the tab.
 *
 *   Projects     one row per project (new in 1.0)             ./ProjectsTab
 *   Work         the 0.24 Workflow report + a project filter   ./WorkTab
 *   Sent back    the Workflow report's Sent back card          ./SentBackTab
 *   Usage        the Usage Optimizer, Usage history and what
 *                scheduled runs cost, with an account switch   ./UsageTab
 *   Couldn't do  the counts by reason and the list             ./CouldntDoTab
 *
 * Doors: the lower bar's Reports (./ReportsDoor: after Terminals ▾,
 * outside the loop's arrows), the top box (./actions `reportsActions`, read
 * by the palette's catalog), the Usage popover's footer, the Needs you History
 * foot (./ReportsLink), each project's How it's doing card
 * (./HowItsDoing). The old Workflow and Usage Optimizer dialogs' commands
 * (`workflow.open`, `optimizer.open`: their sidebar bars and palette rows)
 * open the Work and Usage tabs (extensions/host `moveCommand`). */

import { useEffect, useRef, type KeyboardEvent as ReactKeyboardEvent } from "react";
import { Icon } from "../../icons";
import { btnClass } from "../ui/Button";
import { toast } from "../../lib/toast";
import { REPORTS_LEDE, REPORTS_TABS, REPORTS_TAB_LABEL, REPORTS_TITLE, openReports, useReportsTab, type ReportsTab } from "./address";
import { exportCsv } from "./reportsData";
import { useCouldntDo } from "../../lib/couldntDo";
import { ProjectsTab } from "./ProjectsTab";
import { WorkTab } from "./WorkTab";
import { SentBackTab } from "./SentBackTab";
import { UsageTab } from "./UsageTab";
import { CouldntDoTab } from "./CouldntDoTab";
import "./reports.css";

// ---- the page --------------------------------------------------------------------

export function ReportsPage() {
  const tab = useReportsTab((s) => s.tab);
  const open = useCouldntDo().data?.open ?? 0;
  const ref = useRef<HTMLDivElement>(null);
  const body = useRef<HTMLDivElement>(null);
  // A tab switch starts the tab at its top.
  useEffect(() => {
    body.current?.scrollTo?.({ top: 0 });
  }, [tab]);
  const onKeyDown = (e: ReactKeyboardEvent<HTMLDivElement>) => {
    const at = REPORTS_TABS.indexOf(tab);
    const to = e.key === "ArrowRight" ? (at + 1) % REPORTS_TABS.length : e.key === "ArrowLeft" ? (at - 1 + REPORTS_TABS.length) % REPORTS_TABS.length : e.key === "Home" ? 0 : e.key === "End" ? REPORTS_TABS.length - 1 : -1;
    if (to < 0) return;
    e.preventDefault();
    openReports(REPORTS_TABS[to]);
    ref.current?.querySelectorAll<HTMLElement>('[role="tab"]')[to]?.focus();
  };
  return (
    <main id="reports-page" className="rpt-page" aria-label={REPORTS_TITLE} data-tab={tab} ref={body}>
      <div className="rpt-page-col">
        <h1 className="rpt-title">{REPORTS_TITLE}</h1>
        <p className="rpt-lede">{REPORTS_LEDE}</p>
        <div className="rpt-tabs-row">
          <div className="rpt-tabs" role="tablist" aria-label="Numbers" ref={ref} onKeyDown={onKeyDown}>
            {REPORTS_TABS.map((t) => (
              <button
                key={t}
                type="button"
                role="tab"
                id={"reports-tab-" + t}
                aria-selected={tab === t}
                aria-controls="reports-panel"
                tabIndex={tab === t ? 0 : -1}
                className={"rpt-tab-btn" + (tab === t ? " is-on" : "")}
                onClick={() => openReports(t)}
              >
                {REPORTS_TAB_LABEL[t]}
                {t === "couldnt-do" && open > 0 && <span className="rpt-tab-n">{open}</span>}
              </button>
            ))}
          </div>
          <button type="button" className={btnClass("ghost", "sm") + " rpt-export"} id="reports-export" onClick={() => exportCsv(tab) || toast("Nothing to export on this tab yet.", { icon: "st-idle" })}>
            <Icon name="external" size={12} />
            Export
          </button>
        </div>
        <div id="reports-panel" role="tabpanel" aria-labelledby={"reports-tab-" + tab}>
          <TabBody tab={tab} />
        </div>
      </div>
    </main>
  );
}

function TabBody({ tab }: { tab: ReportsTab }) {
  if (tab === "work") return <WorkTab />;
  if (tab === "sent-back") return <SentBackTab />;
  if (tab === "usage") return <UsageTab />;
  if (tab === "couldnt-do") return <CouldntDoTab />;
  return <ProjectsTab />;
}
