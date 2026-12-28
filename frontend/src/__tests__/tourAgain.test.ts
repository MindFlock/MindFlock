/** The tour can be found again (first-time judge, finding 10): Help has
 * "Show me around (1 min)", which starts the one tour, and Start's welcome
 * card waits for its answer across a reload (a reload is not Got it). */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { helpEntries } from "../components/help/HelpMenu";
import type { MenuItem } from "../components/ui/Menu";
import * as W from "../components/onboarding/WelcomeTour";
import { useUi } from "../state/store";
import WELCOME_SRC from "../components/onboarding/WelcomeTour.tsx?raw";
import HELP_SRC from "../components/help/HelpMenu.tsx?raw";

const noop = () => {};
const acts = { ask: noop, stopAll: noop, shortcuts: noop, docs: noop, tour: vi.fn(), whatsNew: noop, report: noop, about: noop, drafts: noop, restart: noop, updates: noop };
const state = { version: "0.24.0", update: { kind: "current" as const }, page: null, drafts: 0, guest: false };

describe("Help › Show me around", () => {
  it("is a Help row, after Docs, and starts the one tour", () => {
    const es = helpEntries(state, acts) as MenuItem[];
    const ids = es.map((e) => e.id);
    expect(ids.indexOf("tour")).toBe(ids.indexOf("docs") + 1);
    const row = es.find((e) => e.id === "tour")!;
    expect(row.label).toBe("Show me around (1 min)");
    row.onSelect!();
    expect(acts.tour).toHaveBeenCalled();
    expect(HELP_SRC).toContain("tour: () => showMeAround(),");
  });
  it("a guest link has none (no + New for it to show)", () => {
    expect((helpEntries({ ...state, guest: true }, acts) as MenuItem[]).map((e) => e.id)).not.toContain("tour");
  });
  it("starting it opens the welcome tour, and the card says where it is again", () => {
    useUi.setState({ tourOpen: true, coachTour: null });
    W.showMeAround();
    expect(useUi.getState().tourOpen).toBe(false);
    expect(useUi.getState().coachTour).toBeTruthy();
    expect(W.ONLY_TOUR).toContain("Help › Show me around");
    expect(W.ONLY_TOUR).not.toContain("the only tour");
  });
});

describe("Start's card waits for its answer", () => {
  const store = new Map<string, string>();
  beforeEach(() => {
    store.clear();
    vi.stubGlobal("localStorage", {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => void store.set(k, v),
      removeItem: (k: string) => void store.delete(k),
    });
  });
  afterEach(() => vi.unstubAllGlobals());

  it("Start's card is noted as waiting; asked for again, it is not", () => {
    W.showWelcome();
    expect(W.pendingWelcome()).toBeNull();
    W.showWelcome({ agent: "Claude Code", title: "health-endpoint" });
    expect(W.pendingWelcome()).toEqual({ agent: "Claude Code", title: "health-endpoint" });
    W.clearPending();
    expect(W.pendingWelcome()).toBeNull();
  });
  it("after a reload an unanswered card comes back; any close is its answer", () => {
    expect(WELCOME_SRC).toMatch(/function useBackUnanswered\(\) \{[\s\S]*?const about = pendingWelcome\(\);[\s\S]*?if \(!useUi\.getState\(\)\.tourOpen\) showWelcome\(about\);/);
    expect(WELCOME_SRC).toMatch(/else if \(wasOpen\) \{\s+setWasOpen\(false\);\s+clearPending\(\);\s+useUi\.getState\(\)\.markWelcomeTourSeen\(\);/);
    expect(WELCOME_SRC).toContain("useSeenOnClose();\n  useBackUnanswered();");
  });
  it("a broken note is no card", () => {
    store.set(W.PENDING_KEY, "{not json");
    expect(W.pendingWelcome()).toBeNull();
  });
});
