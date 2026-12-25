/** Settings › Experimental › Code tree (SPEC §9.7, OD-82).
 *
 * The Map's picture of the project's folders, as a pane tab. Off by default:
 * its two useful facts (who else changed a file, how many files import it)
 * are on the Diff tab (grid/DiffFacts.tsx) whether this is on or not. On, the
 * tile head gets its Map tab back (and the tab arrives by itself again when a
 * plan, a rule hit or merge trouble calls for it); the tree is built only
 * when the tab is opened, never at session start.
 *
 * The rules are NOT behind this switch: Keep out, Only here, fences, the push
 * gate and Plan first are enforced by the server either way, and every link
 * that lands on them (a refused push, a plan to approve, ⋯ › Code map,
 * Ctrl+K M) still opens the Map panel while you are on it.
 *
 * Per browser, in localStorage (`mf_code_tree`), like the record of when this
 * browser last looked at a Map (lib/codemapSeen, `mf_codemap_seen`), which is
 * what decides the first value: someone who opened a Map here in the last 30
 * days finds it on, marked "On: you used it before"; everyone else finds it
 * off. That first value is written down on the first read, so it never flips
 * later by itself as the 30 days run out. */

import { useSyncExternalStore } from "react";
import { Card } from "../../ui/Card";
import { Row } from "../../ui/Row";
import { Switch } from "../../ui/Switch";

const KEY = "mf_code_tree";
/** The record lib/codemapSeen keeps: `{title: epoch seconds}` per Map open. */
const SEEN_KEY = "mf_codemap_seen";
/** "Opened the Map in the last 30 days." */
export const USED_WITHIN_S = 30 * 24 * 3600;

/** on = turned on here; off = turned off here (or a new install);
 * used = on because this browser opened a Map in the last 30 days. */
export type CodeTreeState = "on" | "off" | "used";

let cache: CodeTreeState | null = null;
const listeners = new Set<() => void>();

/** Whether `seen` (the `mf_codemap_seen` record) holds a Map open within the
 * last 30 days of `nowS`. Pure. */
export function usedRecently(seen: unknown, nowS: number): boolean {
  if (!seen || typeof seen !== "object") return false;
  const floor = nowS - USED_WITHIN_S;
  return Object.values(seen as Record<string, unknown>).some((v) => typeof v === "number" && v >= floor);
}

function readSeen(): unknown {
  try {
    const raw = localStorage.getItem(SEEN_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function write(v: CodeTreeState): void {
  try {
    localStorage.setItem(KEY, v);
  } catch {
    /* private window / blocked storage: it holds for this page life */
  }
}

/** The switch's state; the first read on this browser decides it from the
 * Map record and writes it down. */
export function codeTreeState(nowS = Date.now() / 1000): CodeTreeState {
  if (cache) return cache;
  let v: string | null = null;
  try {
    v = localStorage.getItem(KEY);
  } catch {
    v = null;
  }
  if (v === "on" || v === "off" || v === "used") {
    cache = v;
    return v;
  }
  cache = usedRecently(readSeen(), nowS) ? "used" : "off";
  write(cache);
  return cache;
}

/** Whether the Code tree is on (the Map tab in the tile head). */
export function codeTreeOn(): boolean {
  return codeTreeState() !== "off";
}

export function setCodeTree(on: boolean): void {
  cache = on ? "on" : "off";
  write(cache);
  for (const fn of listeners) fn();
}

export function subscribeCodeTree(fn: () => void): () => void {
  listeners.add(fn);
  const onStorage = (e: StorageEvent) => {
    if (e.key !== KEY) return;
    cache = null;
    fn();
  };
  if (typeof window !== "undefined") window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(fn);
    if (typeof window !== "undefined") window.removeEventListener("storage", onStorage);
  };
}

/** Forget the cached state (tests, after they change localStorage). */
export function resetCodeTreeForTests(): void {
  cache = null;
}

const read = () => codeTreeState();

/** The switch, live: every pane and this card follow a flip at once (and
 * another tab of this browser, through the storage event). */
export function useCodeTree(): { on: boolean; used: boolean } {
  const s = useSyncExternalStore(subscribeCodeTree, read, read);
  return { on: s !== "off", used: s === "used" };
}

/** The row's help line (at most 80 characters, SPEC §9.1). */
export const CODE_TREE_HELP = "A tab with the project's folders and the files your sessions changed";

/** The Code tree row, for the Experimental screen to place in its card. */
export function CodeTreeRow() {
  const { on, used } = useCodeTree();
  return (
    <Row
      id="experimental-code-tree"
      label="Code tree"
      help={CODE_TREE_HELP}
      chips={["This browser", ...(on && used ? ["On: you used it before"] : [])]}
    >
      <Switch checked={on} onChange={setCodeTree} />
    </Row>
  );
}

/** Settings › Experimental's Code tree card (until the Experimental screen,
 * T-162, gathers every experiment into its cards). */
export function CodeTree() {
  return (
    <Card title="Session tabs" sub="A changed file's facts are always on the Diff tab.">
      <CodeTreeRow />
    </Card>
  );
}
