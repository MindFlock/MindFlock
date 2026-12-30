/** The tour can be found again (first-time judge, finding 10): Help has
 * "Show me around (1 min)", which starts the one tour; the welcome card,
 * asked for again, is only for now. */

import { describe, expect, it, vi } from "vitest";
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

describe("the welcome card asked for again", () => {
  it("opens without a note to come back: nothing waits across a reload any more", () => {
    W.showWelcome();
    expect(useUi.getState().tourOpen).toBe(true);
    useUi.getState().finishTour();
    expect(WELCOME_SRC).not.toMatch(/mf_welcome_pending|pendingWelcome|useBackUnanswered/);
    expect(WELCOME_SRC).toMatch(/else if \(wasOpen\) \{\s+setWasOpen\(false\);\s+useUi\.getState\(\)\.markWelcomeTourSeen\(\);/);
  });
});
