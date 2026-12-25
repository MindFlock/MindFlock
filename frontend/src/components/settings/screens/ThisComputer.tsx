/** Settings › Health › This computer (SPEC §9.3): how MindFlock looks after
 * the machine it runs on — keep it awake, make room when the CPU is busy,
 * keep its own helpers in check, put idle agents to sleep. The rows moved
 * here from General's fold (T-061); they are defined in General.tsx
 * (ThisComputerRows) beside the words tests and the search index read. */

import type { ScreenProps } from "../SettingsDialog";
import { Card } from "../../ui/Card";
import { ThisComputerRows } from "./General";

export function ThisComputer(_: ScreenProps) {
  return (
    <Card title="This computer" sub="Sleep, CPU and memory on this machine">
      <ThisComputerRows />
    </Card>
  );
}
