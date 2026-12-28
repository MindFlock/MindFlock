/** Settings › Accounts & limits › Spending (SPEC §9.4): what a session may
 * cost and what happens when usage comes back. These rows lived in General's
 * "Cost, restarts, memory and sleep" fold; the per-session budget's real home
 * is beside the accounts it spends (T-061). Model downshift (from Agent
 * teams) and Keep usage windows warm (from Agents) moved here with T-073;
 * both keep their settings keys (`general.model_downshift`,
 * /api/window-refresh) and so their saved values. */

import type { ScreenProps } from "../SettingsDialog";
import { InfoTip } from "../../InfoTip";
import { Card } from "../../ui/Card";
import { SettingNumberRow, SettingSwitchRow } from "../rows";
import { WindowRefresh } from "./accounts/WindowRefresh";

export const MODEL_DOWNSHIFT_LABEL = "Switch to the next model when one runs out";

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
        label="Usage window, in dollars"
        help="Your plan's allowance per window, in API dollars, for the sidebar's Usage bar"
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
      {/* One model spent while the plan has room (backend
          core/model_downshift.py): on by default (unset reads as on). A
          session whose newest notice is "your Fable limit resets Nov 30" is
          switched to the next model down and told to carry on. */}
      <SettingSwitchRow
        id="accounts-model-downshift"
        group="general"
        field="model_downshift"
        dflt={true}
        label={
          <>
            {MODEL_DOWNSHIFT_LABEL}
            <InfoTip>
              When a session runs out of one model while your plan still has room (Claude: “your Fable limit resets…”),
              MindFlock switches it to the next one down (Fable → Opus → Sonnet → Haiku) and tells it to carry on, so the
              work doesn't stop.
            </InfoTip>
          </>
        }
        help="Fable → Opus → Sonnet → Haiku, so the work doesn't stop"
      />
      <WindowRefresh />
    </Card>
  );
}
