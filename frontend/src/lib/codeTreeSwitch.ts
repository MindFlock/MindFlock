/** The Code tree switch's state (Settings › Experimental › Code tree: the Map
 * tab in the tile head), kept per browser. The row that draws it is
 * components/settings/experimental/CodeTree.tsx; it lives here so the store
 * can read it as it boots. */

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

/** The saved tab of each pane as this build can open it: with the Code tree
 * off there is no Map tab, so a pane left on Map in 0.24 opens on Diff, where
 * the Map's facts are now (SPEC §14.1). */
export function openableTabs(saved: Record<string, string>, treeOn = codeTreeOn()): Record<string, string> {
  if (treeOn || !Object.values(saved).includes("map")) return saved;
  return Object.fromEntries(Object.entries(saved).map(([t, tab]) => [t, tab === "map" ? "diff" : tab]));
}
