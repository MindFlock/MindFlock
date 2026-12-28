/** How big a plan is, in one line above a long plan card (judge 6 daily,
 * finding 3: "one line above the plan, such as '30 steps in 6 parts ·
 * touches 6 files', so I don't have to read 120 lines to know how big it
 * is"). Only honest counts read off the plan's own text:
 *
 *   steps   the top-level numbered items, or with none numbered every
 *           top-level item (a nested item is part of its step)
 *   parts   the headings at the plan's main level (the shallowest level
 *           used more than once; a lone title heading is not a part)
 *   files   the distinct file paths the plan names
 *
 * A count it can't make is left out, and with nothing to count there is no
 * line at all (""). Pure. */

import { planBlocks, type PlanBlock } from "./planPrompt";

/** A file the plan names: a path with a folder ("src/api/users.ts",
 * "backend/web/") or a bare name with a code or docs extension. */
const FILE_RE =
  /(?:^|[\s`'"(\[])((?:[\w.-]+\/)+[\w.-]*|[\w-]+(?:\.[\w-]+)*\.(?:py|ts|tsx|js|jsx|mjs|cjs|go|rs|rb|java|kt|swift|c|h|cc|cpp|cs|php|sql|sh|md|json|toml|ya?ml|css|scss|html|vue|svelte|lock|txt|ini|cfg))(?=$|[\s`'"),.:;\]])/g;

/** The distinct files `text` names. Pure. */
export function filesNamed(blocks: readonly PlanBlock[]): string[] {
  const seen = new Set<string>();
  for (const b of blocks) {
    if (b.kind === "gap") continue;
    const text = b.text;
    for (const m of text.matchAll(FILE_RE)) {
      const f = m[1].replace(/[.:]+$/, "");
      // A URL's host and path, a version ("1.4.0") or a bare "/" are not files.
      if (!f || /^(https?:|www\.)/i.test(f) || /^\d+(\.\d+)+$/.test(f) || f === "/" || f.startsWith("//")) continue;
      if (/:\/\//.test(text.slice(Math.max(0, (m.index || 0) - 8), (m.index || 0) + 1))) continue;
      seen.add(f);
    }
  }
  return [...seen];
}

const plural = (n: number, one: string) => n + " " + one + (n === 1 ? "" : "s");

/** "30 steps in 6 parts · names 6 files", or "" when nothing can be
 * counted. Pure. */
export function planSizeLine(md: string): string {
  const blocks = planBlocks(md);
  // Numbered items are the steps when a plan numbers them (its "Done when"
  // bullets are not steps); else every top-level item.
  const top = blocks.filter((b): b is Extract<PlanBlock, { kind: "li" }> => b.kind === "li" && b.depth === 0);
  const steps = top.some((b) => b.ordered) ? top.filter((b) => b.ordered).length : top.length;
  const levels = new Map<number, number>();
  for (const b of blocks) if (b.kind === "h") levels.set(b.level, (levels.get(b.level) || 0) + 1);
  const main = [...levels.entries()].filter(([, n]) => n > 1).sort((a, b) => a[0] - b[0])[0];
  const parts = main ? main[1] : 0;
  const files = filesNamed(blocks).length;
  const out: string[] = [];
  if (steps) out.push(plural(steps, "step") + (parts > 1 ? " in " + parts + " parts" : ""));
  else if (parts > 1) out.push(parts + " parts");
  if (files) out.push("names " + plural(files, "file"));
  return out.join(" · ");
}
