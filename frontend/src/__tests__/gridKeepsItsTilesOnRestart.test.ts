/** The grid keeps its tiles while the server restarts.
 *
 * Found using it for real (wave 1.35, use-it): on a restart the page's
 * session read failed for a moment; react-query then says "error" (not
 * success) and keeps the rows it had, and the grid, which waited on
 * `isSuccess` for its first snapshot, drew "Restoring sessions…" above the
 * live tiles, pushing them down. It waits on the first snapshot itself. */

import { QueryClient } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";

vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

import { gridReady } from "../components/grid/TerminalGrid";

describe("the grid's first snapshot", () => {
  it("is ready once rows came, empty or not; not before", () => {
    expect(gridReady(undefined)).toBe(false);
    expect(gridReady([])).toBe(true);
    expect(gridReady([{ title: "count-py" }])).toBe(true);
  });

  it("a read failing after that (a restart) keeps it ready", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    qc.setQueryData(["instances"], [{ title: "count-py" }]);
    await qc
      .fetchQuery({ queryKey: ["instances"], queryFn: () => Promise.reject(new Error("server restarting")), staleTime: 0 })
      .catch(() => undefined);
    const state = qc.getQueryState<unknown[]>(["instances"]);
    expect(state?.status).toBe("error"); // what `isSuccess` read: not success
    expect(gridReady(state?.data)).toBe(true); // the rows are still there
  });
});
