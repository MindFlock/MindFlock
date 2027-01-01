/** The read-outs at the top of a session's ⋯ menu — the ones its header
 * leaves out (the cost chip, the diff-stat, the memory number) — as labelled
 * rows, not one dense line ("Claude · ~$0 · 0/200k +4 −0 · 2 files" read as
 * code to a non-programmer; workspace sweep, pass 2). Each row's tooltip
 * keeps the long form. Pure: the Pane passes what its header hides. */
import type { Instance, SessionMemory } from "../api/types";
import { fmtTokens, fmtUsd, provLabel } from "./format";
import { fmtMb, memoryTip } from "./sessionMemory";
import { lacks } from "./capabilities";

export interface Readout {
  label: string;
  value: string;
  tip: string;
}

export function paneMenuReadout(
  inst: Instance,
  hidden: { cost: boolean; diff: boolean; mem: SessionMemory | null },
  /** Why its token use can't be read (lib/capabilities `usage`), "" when
   * it can: then the cost is unknown, never ~$0.00. */
  noUsage: string = lacks(inst.provider, "usage"),
): Readout[] {
  const out: Readout[] = [];
  if (hidden.cost) {
    const prov = provLabel(inst.provider);
    out.push(
      noUsage
        ? { label: "Cost", value: "Unknown" + (prov ? " · " + prov : ""), tip: noUsage }
        : {
            label: "Cost",
            value: "~" + fmtUsd(inst.tokens_cost || 0) + (prov ? " · " + prov : ""),
            tip: "What this session's tokens would cost at API prices, so far (an estimate; on a plan you don't pay it per session)",
          }
    );
    const win = inst.tokens_ctx_window || 0;
    if (win) {
      const used = inst.tokens_ctx || 0;
      out.push({
        label: "Context",
        value: fmtTokens(used) + " of " + fmtTokens(win) + " (" + Math.round((100 * used) / win) + "%)",
        tip: "How full the agent's working memory of this conversation is; near full, it sums up and forgets older detail",
      });
    }
  }
  if (hidden.diff) {
    const ds = inst.diff_stat;
    const files = ds?.files || 0;
    out.push({
      label: "Changes",
      value: "+" + (ds?.additions || 0) + " −" + (ds?.deletions || 0) + " in " + files + (files === 1 ? " file" : " files"),
      tip: "Lines added and removed against the branch it started from",
    });
  }
  if (hidden.mem) {
    const m = hidden.mem;
    out.push({
      label: "Memory",
      value: fmtMb(m.mb) + ((m.peak_mb || 0) > m.mb ? " (peak " + fmtMb(m.peak_mb) + ")" : ""),
      tip: memoryTip(m),
    });
  }
  return out;
}
