/** Settings › Accounts & limits › Spending (SPEC §9.4): what a session may
 * cost and what happens when usage comes back. These rows lived in General's
 * "Cost, restarts, memory and sleep" fold; the per-session budget's real home
 * is beside the accounts it spends (T-061). Model downshift and keeping
 * usage windows warm stay where their screens draw them today (Agent teams,
 * Agents) until their own tickets move them. */

import type { ScreenProps } from "../SettingsDialog";
import { InfoTip } from "../../InfoTip";
import { Card } from "../../ui/Card";
import { SettingNumberRow, SettingSwitchRow } from "../rows";

export function Spending(_: ScreenProps) {
  return (
    <Card title="Spending" sub="Estimates from each agent's usage, not billed dollars">
      <SettingNumberRow
        id="accounts-session-budget"
        group="general"
        field="session_budget_usd"
        unit="USD"
        default={0}
        label="Per-session budget"
        help="One alert when a session's estimated cost passes this; 0 is off"
      />
      <SettingNumberRow
        id="accounts-window-budget"
        group="general"
        field="window_budget_usd"
        unit="USD"
        default={0}
        label="Plan-window budget"
        help="Powers the “% left” in the sidebar's Usage bar; 0 is off"
      />
      {/* Auto-resume after a usage limit: nudge a session that ran out
          mid-task to carry on once the window reopens. Unset reads as on
          (settings.GeneralSettings). */}
      <SettingSwitchRow
        id="accounts-resume-on-reset"
        group="general"
        field="resume_on_usage_reset"
        dflt={true}
        label={
          <>
            Resume when usage comes back
            <InfoTip>
              An agent that runs out of usage waits on its limit screen, even after the window resets. With this on,
              MindFlock tells it to continue the moment usage returns. Sessions with something queued resume either
              way.
            </InfoTip>
          </>
        }
        help="Tells a session that ran out to carry on once usage resets"
      />
    </Card>
  );
}
