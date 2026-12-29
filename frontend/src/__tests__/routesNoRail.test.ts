/** Routes is about routes: the session list is not on it until you ask. */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { useUi } from "../state/store";

const ui = () => useUi.getState();

describe("the session list on Routes", () => {
  beforeEach(() => {
    const kept = new Map<string, string>();
    vi.stubGlobal("localStorage", {
      getItem: (k: string) => kept.get(k) ?? null,
      setItem: (k: string, v: string) => void kept.set(k, String(v)),
      removeItem: (k: string) => void kept.delete(k),
    });
    useUi.setState({ view: "grid", narrow: false, openDialog: null, sidebarHidden: false });
  });

  it("goes on the way in and is back on the way out, on the Canvas tab too", () => {
    ui().setView("routes");
    expect(ui().sidebarHidden).toBe(true);
    ui().setView("sky");
    expect(ui().sidebarHidden).toBe(true);
    ui().setView("grid");
    expect(ui().sidebarHidden).toBe(false);
  });

  it("shown on Routes by hand, it stays shown there and changes nothing elsewhere", () => {
    ui().setView("routes");
    ui().toggleSidebar();
    ui().setView("grid");
    ui().toggleSidebar();
    expect(ui().sidebarHidden).toBe(true);
    ui().setView("routes");
    expect(ui().sidebarHidden).toBe(false);
    ui().setView("grid");
    expect(ui().sidebarHidden).toBe(true);
  });

  it("Incoming opened over Routes has the list, as from any page", () => {
    ui().setView("routes");
    useUi.setState({ openDialog: "intake" });
    expect(ui().sidebarHidden).toBe(false);
    useUi.setState({ openDialog: null });
    expect(ui().sidebarHidden).toBe(true);
  });

  it("a narrow window's overlay is left alone", () => {
    ui().setNarrow(true);
    ui().toggleSidebar();
    ui().setView("routes");
    expect(ui().sidebarHidden).toBe(false);
  });
});
