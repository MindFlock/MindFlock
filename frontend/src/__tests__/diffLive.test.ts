/** An open Diff tab follows the worktree (lib/diffLive): within a second or
 * two of an edit, where the row's diff stats took 2 to 15 s. A tab that is
 * not open or not on screen asks nothing. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

const { watchDiff, DIFF_LIVE_MS, DIFF_LIVE_MAX_MS } = await import("../lib/diffLive");

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

/** A watch over a scripted worktree: `stamp` is what the server would say. */
function rig(over: { shown?: () => boolean; stamp?: string; fail?: boolean } = {}) {
  const s = { stamp: over.stamp ?? "a", reads: 0, changes: 0, fail: !!over.fail, gone: false, trouble: [] as boolean[] };
  const stop = watchDiff({
    read: async () => {
      s.reads++;
      if (s.gone) throw new Error("404");
      if (s.fail) throw new Error("500");
      return s.stamp;
    },
    shown: over.shown || (() => true),
    onChange: () => s.changes++,
    onTrouble: (t) => s.trouble.push(t),
    final: (err) => (err as Error).message === "404",
  });
  return { s, stop, step: (ms = DIFF_LIVE_MS) => vi.advanceTimersByTimeAsync(ms) };
}

describe("watchDiff", () => {
  it("asks about once a second, well inside the two the tab promises", () => {
    expect(DIFF_LIVE_MS).toBeGreaterThanOrEqual(1000);
    expect(DIFF_LIVE_MS).toBeLessThanOrEqual(1500);
  });

  it("takes the first stamp as where the tab stands, and says nothing", async () => {
    const { s, step } = rig();
    await step(0);
    expect(s.reads).toBe(1);
    await step();
    await step();
    expect(s.reads).toBe(3);
    expect(s.changes).toBe(0);
  });

  it("an edit is a change at the next ask, once", async () => {
    const { s, step } = rig();
    await step(0);
    s.stamp = "b";
    await step();
    expect(s.changes).toBe(1);
    await step();
    await step();
    expect(s.changes).toBe(1);
    s.stamp = "c";
    await step();
    expect(s.changes).toBe(2);
  });

  it("a tab that is not on screen asks nothing, and catches up when it is", async () => {
    let shown = false;
    const { s, step } = rig({ shown: () => shown });
    await step(0);
    await step(DIFF_LIVE_MS * 5);
    expect(s.reads).toBe(0);
    shown = true;
    await step();
    expect(s.reads).toBe(1);
    shown = false;
    s.stamp = "b";
    await step(DIFF_LIVE_MS * 5);
    expect(s.reads).toBe(1);
    shown = true;
    await step();
    expect(s.changes).toBe(1);
  });

  it("stopped, it never asks again", async () => {
    const { s, stop, step } = rig();
    await step(0);
    stop();
    s.stamp = "b";
    await step(DIFF_LIVE_MS * 5);
    expect(s.reads).toBe(1);
    expect(s.changes).toBe(0);
  });

  it("a server without the route ends the watch quietly", async () => {
    const { s, step } = rig();
    await step(0);
    s.gone = true;
    await step();
    expect(s.reads).toBe(2);
    await step(DIFF_LIVE_MS * 20);
    expect(s.reads).toBe(2);
    expect(s.changes).toBe(0);
    expect(s.trouble).toEqual([]);
  });

  it("a failed ask, or no stamp, keeps watching, less often, and says so once", async () => {
    for (const how of ["fail", "empty"] as const) {
      const { s, step } = rig();
      await step(0);
      expect(s.reads).toBe(1);
      if (how === "fail") s.fail = true;
      else s.stamp = "";
      await step(); // asks: not told
      expect(s.reads).toBe(2);
      expect(s.trouble).toEqual([true]);
      await step(DIFF_LIVE_MS * 2 - 1);
      expect(s.reads).toBe(2); // the next ask waits twice as long
      await step(1);
      expect(s.reads).toBe(3);
      await step(DIFF_LIVE_MS * 4);
      expect(s.reads).toBe(4); // and then twice that
      expect(s.trouble).toEqual([true]);
      // Answered again, with an edit made meanwhile: it says so and loads.
      s.fail = false;
      s.stamp = "b";
      await step(DIFF_LIVE_MAX_MS);
      expect(s.trouble).toEqual([true, false]);
      expect(s.changes).toBe(1);
      const n = s.reads;
      await step();
      expect(s.reads).toBe(n + 1); // back to its usual pace
    }
  });

  it("never waits longer than DIFF_LIVE_MAX_MS between asks", async () => {
    const { s, step } = rig({ fail: true });
    await step(0);
    await step(DIFF_LIVE_MAX_MS * 4);
    const n = s.reads;
    await step(DIFF_LIVE_MAX_MS);
    expect(s.reads).toBe(n + 1);
  });

  it("a first ask that failed loads the diff once it is answered: it never knew where the tab stood", async () => {
    const { s, step } = rig({ fail: true });
    await step(0);
    expect(s.trouble).toEqual([true]);
    s.fail = false;
    await step(DIFF_LIVE_MS * 2);
    expect(s.trouble).toEqual([true, false]);
    expect(s.changes).toBe(1);
    await step();
    expect(s.changes).toBe(1);
  });

  it("one ask at a time: a slow answer delays the next, never stacks", async () => {
    let release: (v: string) => void = () => {};
    let reads = 0;
    watchDiff({
      read: () => {
        reads++;
        return new Promise<string>((r) => (release = r));
      },
      shown: () => true,
      onChange: () => {},
    });
    await vi.advanceTimersByTimeAsync(DIFF_LIVE_MS * 6);
    expect(reads).toBe(1);
    release("a");
    await vi.advanceTimersByTimeAsync(DIFF_LIVE_MS);
    expect(reads).toBe(2);
  });
});

describe("the Diff tab wires it", () => {
  const src = code("components/grid/DiffTab.tsx");
  it("only the active tab watches, and only while it is on screen", () => {
    expect(src).toMatch(/useEffect\(\(\) => \{\s*if \(!active\) return;\s*return watchDiff\(\{/);
    expect(src).toContain('instApi<{ stamp?: string | null }>(title, "/diff-stamp")');
    expect(src).toContain("shown: () => !document.hidden && !!rootNow.current && rootNow.current.getClientRects().length > 0,");
    expect(src).toContain("}, [active, title]);");
  });
  it("the root is known to the watch's first ask, so an edit in the tab's first second is shown", () => {
    // From state it came a render late: the first ask found no root, waited a
    // round, and an edit made meanwhile went into the starting stamp (CI).
    expect(src).toMatch(/const rootRef = useCallback\(\(el: HTMLElement \| null\) => \{\s*rootNow\.current = el;\s*setRootEl\(el\);\s*\}, \[\]\);/);
    expect(src).not.toContain("rootNow.current = rootEl;");
    expect(src).not.toContain("ref={setRootEl}");
  });
  it("a hand edit in the file view loads the diff again at once", () => {
    expect(src).toContain("onSaved={() => void load()}");
    expect(code("components/files/FileView.tsx")).toContain("p.onSaved?.();");
  });
  it("a watch that cannot follow says so in the toolbar; only a missing route ends it", () => {
    expect(src).toContain("onTrouble: setNotFollowing,");
    expect(src).toContain("final: (err) => err instanceof ApiError && err.status === 404,");
    expect(src).toContain("{notFollowing && (");
    expect(src).toContain("Not following edits now");
  });
  it("a moved stamp loads the diff again, like the row's stats", () => {
    expect(src).toContain("onChange: () => setLive((n) => n + 1),");
    expect(src).toContain("}, [active, load, stamp, live]);");
  });
});
