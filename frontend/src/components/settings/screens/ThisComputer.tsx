/** Settings › Health › This computer (SPEC §9.3): how MindFlock looks after
 * the machine it runs on — keep it awake, make room when the CPU is busy,
 * keep its own helpers in check, put idle agents to sleep, how many agents
 * run at once — and, in More options, the memory thresholds (T-067: they
 * were settings.json only). The first four rows moved here from General's
 * fold (T-061); they are defined in General.tsx (ThisComputerRows) beside
 * the words tests and the search index read.
 *
 * A row whose setting an environment variable overrides right now carries
 * "Set by environment" (SPEC §9.1), from the registry's `set_by_env`. */

import type { ScreenProps } from "../SettingsDialog";
import { Card } from "../../ui/Card";
import { SettingNumberRow } from "../rows";
import { useSettingsSchema } from "../SettingsNav";
import { ThisComputerRows, type EnvChip } from "./General";

/** The words on a row an environment variable overrides. */
export const SET_BY_ENV = "Set by environment";

/** The registry ids an environment variable overrides right now. */
export function envIds(settings: ReadonlyArray<{ id: string; set_by_env?: boolean }> | undefined): Set<string> {
  return new Set((settings || []).filter((d) => d.set_by_env).map((d) => d.id));
}

export function ThisComputer(_: ScreenProps) {
  const env = envIds(useSettingsSchema(true).data?.settings);
  const envChip: EnvChip = (id) => (env.has(id) ? [SET_BY_ENV] : undefined);
  return (
    <Card
      id="health-this-computer"
      title="This computer"
      sub="Sleep, CPU and memory on this machine"
      more={{
        count: 3,
        summary: "When memory counts as low or critical, and sleeping sooner then",
        children: <MemoryRows />,
      }}
    >
      <ThisComputerRows envChip={envChip} />
      {/* The same setting as Agents › Sessions running at once (SPEC §9.3:
          "How many agents at once is in Health › This computer"). */}
      <SettingNumberRow
        id="health-agents-at-once"
        group="general"
        field="max_live_agents"
        min={0}
        placeholder="auto"
        default="by memory"
        chips={envChip("general.max_live_agents")}
        label="Sessions running at once"
        help="More wait in line; 0 is no limit"
      />
    </Card>
  );
}

/** general.memory_* (backend/memory_pressure.py, web/core/sleep.py): when
 * free memory counts as low or critical, and how soon idle agents sleep
 * while it is. Blank is the default. */
export function MemoryRows() {
  return (
    <>
      <SettingNumberRow
        id="health-memory-low"
        group="general"
        field="memory_low_pct"
        unit="%"
        min={0}
        max={100}
        default={8}
        label="Memory counts as low under"
        help="Free memory that counts as low; 0 is off"
      />
      <SettingNumberRow
        id="health-memory-critical"
        group="general"
        field="memory_critical_pct"
        unit="%"
        min={0}
        max={100}
        default={4}
        label="Memory counts as critical under"
        help="Free memory that counts as critical; 0 is off"
      />
      <SettingNumberRow
        id="health-memory-sleep"
        group="general"
        field="memory_sleep_minutes"
        unit="min"
        min={0}
        default={5}
        label="Sleep sooner when memory is low"
        help="Idle minutes before an agent sleeps while memory is low; 0 is off"
      />
    </>
  );
}
