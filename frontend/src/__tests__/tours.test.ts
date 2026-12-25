/// <reference types="vite/client" />
/** The one tour (SPEC §10.3, decision 83): nothing opens by itself over your
 * work. The registry holds only "Show me around (1 min)" (lib/tours), which
 * the one welcome card in the corner starts (onboarding/WelcomeTour); the
 * coach mark (onboarding/CoachTour) draws it, and every exit marks it seen.
 * No dialog, view or control opens a tour, coach mark or pop-up on its own,
 * and Settings › General › Help has "Show the welcome again", no tour list. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import COACH_SRC from "../components/onboarding/CoachTour.tsx?raw";
import WELCOME_SRC from "../components/onboarding/WelcomeTour.tsx?raw";
import WELCOME_CSS from "../components/onboarding/WelcomeTour.css?raw";
import TOPBAR_SRC from "../components/TopBar.tsx?raw";
import CALM_SRC from "../lib/calm.ts?raw";
import GENERAL_SRC from "../components/settings/screens/General.tsx?raw";
import PALETTE_SRC from "../components/palette/CommandPalette.tsx?raw";
import STEP_TASK_SRC from "../components/firstrun/StepTask.tsx?raw";

vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})) }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const storage = new Map<string, string>();
(globalThis as Record<string, unknown>).localStorage = {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
};

const { TOURS, TOUR_IDS, isTourId } = await import("../lib/tours");
const { CoachTour, placeCard, findTarget, revealTarget } = await import("../components/onboarding/CoachTour");
const W = await import("../components/onboarding/WelcomeTour");
const { useUi } = await import("../state/store");

/** Every app source file (no tests), by path. */
const SOURCES = import.meta.glob<string>(["../**/*.ts", "../**/*.tsx", "!../**/__tests__/**", "!../**/*.test.ts"], {
  query: "?raw",
  import: "default",
  eager: true,
});
const filesWith = (re: RegExp) =>
  Object.entries(SOURCES)
    .filter(([, src]) => re.test(src))
    .map(([path]) => path.replace(/^\.\.\//, ""))
    .sort();

describe("the tours registry: one tour", () => {
  it("has only the welcome's Show me around", () => {
    expect([...TOUR_IDS]).toEqual(["welcome"]);
    expect(Object.keys(TOURS)).toEqual(["welcome"]);
    expect(TOURS.welcome.id).toBe("welcome");
    expect(isTourId("welcome")).toBe(true);
    for (const gone of ["new", "sky", "intake", "verify", "schedule", "settings", "people", "voice"]) expect(isTourId(gone), gone).toBe(false);
  });

  it("walks About this page, then Needs you, then + New: three steps of one plain sentence", () => {
    const steps = TOURS.welcome.steps;
    expect(steps.map((s) => s.title)).toEqual(["About this page", "Needs you", "+ New"]);
    expect(steps.map((s) => s.target.split(",")[0])).toEqual(['[data-tour="about-this-page"]', '[data-tour="needs-you"]', '[data-tour="new"]']);
    // today's ids as the fallbacks: the lower bar's Needs you tab and + New
    expect(steps[1].target).toContain("#todo-btn");
    expect(steps[2].target).toContain("#new-btn");
    for (const s of steps) {
      expect(s.body, s.title).not.toContain("\n");
      expect(s.body.replace(/\.$/, ""), s.title).not.toMatch(/\.\s/);
      expect(s.body.length, s.title).toBeLessThanOrEqual(130);
      expect(s.title + s.body, s.title).not.toMatch(/walkthrough|tutorial|engine|orchestrator|\{|`/i);
      expect((s.target.match(/"/g) || []).length % 2, s.target).toBe(0);
      expect((s.target.match(/\[/g) || []).length, s.target).toBe((s.target.match(/\]/g) || []).length);
    }
  });
});

describe("nothing opens by itself (decision 83)", () => {
  it("the auto-open hooks, the ? tour buttons and the replays are gone", () => {
    expect(filesWith(/useAutoTour|openTourOnFirstUse|useTourOnFirstSight|autoTourDue/)).toEqual([]);
    expect(filesWith(/onboarding\/TourButton|onboarding\/replayTour|replayPeopleTour|replayTour\(/)).toEqual([]);
    expect(filesWith(/Replay (the |a )?[\w ]*tour|Replay \$\{/i)).toEqual([]);
    expect(CALM_SRC).not.toContain("firstLaunchTour");
  });

  it("only the welcome card starts a coach tour", () => {
    expect(filesWith(/openCoachTour\(/)).toEqual(["components/onboarding/WelcomeTour.tsx", "state/store.ts"]);
  });

  it("the welcome card opens from Start, and otherwise only when asked for", () => {
    // showWelcome: the first-run card's Start, Settings › General › Help, the palette
    expect(filesWith(/showWelcome\(/)).toEqual([
      "components/firstrun/StepTask.tsx",
      "components/onboarding/WelcomeTour.tsx",
      "components/palette/CommandPalette.tsx",
      "components/settings/screens/General.tsx",
    ]);
    // the store's openTour: the shortcuts sheet's Welcome button (and the card's own showWelcome)
    expect(filesWith(/\.openTour\(\)/)).toEqual(["components/onboarding/WelcomeTour.tsx", "components/palette/ShortcutsSheet.tsx"]);
    expect(STEP_TASK_SRC).toContain("showWelcome({ agent:");
    // the stand-in toast is gone
    expect(STEP_TASK_SRC).not.toContain("toastStore.show(");
  });

  it("the Map tab's tour opens only from its Guide button", () => {
    const map = SOURCES["../components/grid/CodeMapTab.tsx"];
    expect(map).not.toContain("opens itself on the first Map");
    expect(map).not.toContain("mapTourSeen");
    expect(map).toContain("(tour ? closeTour() : openTour())");
  });
});

describe("the one welcome, in the corner", () => {
  // zustand renders its initial state on the server (tourOpen false), so the
  // open card is drawn by WelcomeCard with its line; WelcomeTour gates it.
  const render = () =>
    renderToStaticMarkup(createElement(QueryClientProvider, { client: new QueryClient() }, createElement(W.WelcomeTour)));
  const card = (line: string) => renderToStaticMarkup(createElement(W.WelcomeCard, { line }));

  it("says the exact words: the first bird, Got it, Show me around (1 min), the only tour", () => {
    expect(W.BIRD_TITLE).toBe("Your first bird is flying");
    expect(W.SHOW_ME_AROUND).toBe("Show me around (1 min)");
    expect(W.GOT_IT).toBe("Got it");
    expect(W.ONLY_TOUR.startsWith("This is the only tour. Every page has “About this page”")).toBe(true);
    expect(W.landingLine("Claude Code", "health-endpoint")).toBe(
      "Claude Code is working on health-endpoint. Keep working: Needs you tells you when it wants you."
    );
  });

  it("draws nothing until shown, then a group in the corner that never takes the keyboard", () => {
    useUi.setState({ tourOpen: false, coachTour: null });
    expect(render()).toBe("");
    W.showWelcome({ agent: "Claude Code", title: "health-endpoint" });
    expect(useUi.getState().tourOpen).toBe(true);
    expect(WELCOME_SRC).toContain("if (!open) return null;");
    const html = card(W.landingLine("Claude Code", "health-endpoint"));
    expect(html).toContain('role="group"');
    expect(html).toContain('aria-label="Welcome"');
    expect(html).not.toContain('role="dialog"');
    expect(html).not.toContain("autofocus");
    expect(html).toContain("Your first bird is flying");
    expect(html).toContain("Claude Code is working on health-endpoint.");
    expect(html).toContain(">Got it<");
    expect(html).toContain("Show me around (1 min)");
    expect(html).toContain("This is the only tour.");
    // no focus grab, no trap, no page-wide keys
    expect(WELCOME_SRC).not.toMatch(/autoFocus|\.focus\(|useModalFocus|trapTab|addEventListener\("keydown"/);
    // bottom right over the lower bar, under dialogs and toasts; gone on a phone
    expect(WELCOME_CSS).toMatch(/\.welcome-corner \{[^}]*position: fixed;[^}]*right: var\(--s4\);[^}]*bottom: calc\(var\(--lower-bar-h\) \+ var\(--s3\)\);[^}]*z-index: 55;[^}]*width: 380px;/);
    expect(WELCOME_CSS).toMatch(/@media \(max-width: 599px\) \{\s*\.welcome-corner \{\s*display: none;/);
  });

  it("Show me around closes the card and starts the one tour; any close marks it seen", () => {
    useUi.setState({ tourOpen: true, coachTour: null });
    W.showMeAround();
    expect(useUi.getState().tourOpen).toBe(false);
    expect(useUi.getState().coachTour).toEqual({ id: "welcome", step: 0 });
    // asked for again over the tour: the tour ends, the card shows
    W.showWelcome();
    expect(useUi.getState().coachTour).toBeNull();
    expect(useUi.getState().tourOpen).toBe(true);
    useUi.getState().finishTour();
    expect(WELCOME_SRC).toMatch(/else if \(wasOpen\)[\s\S]{0,120}markWelcomeTourSeen\(\)/);
  });

  it("names the session Start made, else the focused one, else the first; with none, what MindFlock does", () => {
    const rows = [
      { title: "a", program: "claude" },
      { title: "b", program: "codex" },
    ];
    expect(W.welcomeLine({ agent: "Claude Code", title: "x" }, rows, "b")).toContain("Claude Code is working on x.");
    expect(W.welcomeLine(null, rows, "b")).toContain("is working on b.");
    expect(W.welcomeLine(null, rows, null)).toContain("is working on a.");
    expect(W.welcomeLine(null, [], null)).toBe(W.NO_SESSION_LINE);
    expect(W.NO_SESSION_LINE).toContain("Needs you tells you when it wants you.");
  });
});

describe("Settings › General › Help and the palette", () => {
  it("Help has Show the welcome again and no tour list, after the fold", () => {
    expect(GENERAL_SRC).toContain('<h3 className="set-section-title">Help</h3>');
    expect(W.SHOW_WELCOME_AGAIN).toBe("Show the welcome again");
    expect(GENERAL_SRC).toContain("{SHOW_WELCOME_AGAIN}");
    expect(GENERAL_SRC).toContain("onClick={() => showWelcome()}");
    expect(GENERAL_SRC).not.toContain('<h4 className="set-subtitle">Tours</h4>');
    expect(GENERAL_SRC).not.toContain("TOUR_IDS");
    expect(GENERAL_SRC).not.toMatch(/>\s*Replay\s*</);
    // at the bottom of General, not the top
    const body = GENERAL_SRC.slice(GENERAL_SRC.indexOf("export function General("));
    expect(body.indexOf("<Help />")).toBeGreaterThan(body.indexOf("</AdvancedFold>"));
    expect(GENERAL_SRC).toContain('id="general-tours"');
    expect(GENERAL_SRC).toContain("Show hints");
    // the four controls a first-hour user can't use yet wait in the fold
    const fold = GENERAL_SRC.slice(GENERAL_SRC.indexOf('<AdvancedFold id="general-advanced"'));
    for (const key of ['"session_budget_usd"', "<ResumeOnUsageResetRow />", "<ReviveOnStartRow />", "<SleepIdleRow />"])
      expect(fold.slice(0, fold.indexOf("</AdvancedFold>")), key).toContain(key);
  });

  it("the palette has one Show the welcome again row, found by tour / help / how", () => {
    expect(PALETTE_SRC).toContain("label: SHOW_WELCOME_AGAIN");
    expect(PALETTE_SRC).toContain("run: () => showWelcome()");
    expect(PALETTE_SRC).toMatch(/keywords: "tour help how/);
    expect(PALETTE_SRC).not.toContain("TOUR_IDS");
  });
});

describe("the coach mark", () => {
  const steps = [
    { target: "", title: "One", body: "First." },
    { target: "#x", title: "Two", body: "Second." },
    { target: "#y", title: "Three", body: "Third." },
  ];
  const render = (step: number) =>
    renderToStaticMarkup(
      createElement(CoachTour, { steps, step, onStep: () => {}, onClose: () => {}, rootRef: { current: null } })
    );

  it("is a non-modal dialog with a step counter, Back / Next and Skip", () => {
    const html = render(1);
    expect(html).toContain('role="dialog"');
    expect(html).toContain('aria-modal="false"');
    expect(html).toContain("2 of 3");
    expect(html).toContain(">Back<");
    expect(html).toContain(">Next<");
    expect(html).toContain("Skip tour");
    expect(html).toContain("coach-card");
  });

  it("says Done on the last step, and Back is off on the first", () => {
    expect(render(2)).toContain(">Done<");
    expect(render(0)).toMatch(/<button[^>]*disabled=""[^>]*>Back</);
  });

  it("places the card beside a tall column, below a control, above one at the bottom, centred with nothing", () => {
    const W = 1200,
      H = 800,
      cardH = 170;
    expect(placeCard({ x: 0, y: 40, w: 220, h: 700 }, W, H, cardH)).toEqual({ left: 232, top: 40 });
    expect(placeCard({ x: 500, y: 60, w: 120, h: 28 }, W, H, cardH)).toEqual({ left: 500, top: 100 });
    expect(placeCard({ x: 500, y: 740, w: 120, h: 30 }, W, H, cardH).top).toBe(740 - 12 - cardH);
    // a big block filling the height (a checklist in a short window): beside it
    expect(placeCard({ x: 300, y: 10, w: 500, h: 780 }, W, H, cardH).left).toBe(812);
    expect(placeCard(null, W, H, cardH)).toEqual({ left: 440, top: 315 });
    // phone width: inside the screen with 8px to spare
    const narrow = placeCard({ x: 350, y: 60, w: 60, h: 28 }, 420, 800, cardH);
    expect(narrow.left).toBeGreaterThanOrEqual(8);
    expect(narrow.left + Math.min(320, 420 - 16)).toBeLessThanOrEqual(420 - 8);
  });

  it("treats a missing or broken target as nothing to point at", () => {
    const root = {
      querySelectorAll: (sel: string) => {
        if (sel === "((") throw new Error("SyntaxError");
        return [] as unknown as NodeListOf<HTMLElement>;
      },
    } as unknown as ParentNode;
    expect(findTarget(root, "")).toBeNull();
    expect(findTarget(root, "((")).toBeNull();
    expect(findTarget(root, "#absent")).toBeNull();
  });

  it("skips a hidden match in favour of a visible one", () => {
    const el = (w: number) => ({ getBoundingClientRect: () => ({ width: w, height: w }) });
    const hidden = el(0);
    const shown = el(10);
    const root = { querySelectorAll: () => [hidden, shown] } as unknown as ParentNode;
    expect(findTarget(root, ".a, .b")).toBe(shown);
  });

  it("brings every step into view itself: opens a closed fold, scrolls the pane, follows the scroll", () => {
    expect(COACH_SRC).toContain("revealTarget(scope, step.target)");
    expect(COACH_SRC).toMatch(/scrollIntoView\(\{\s*block: [^,]+\? "start" : "center"/);
    expect(COACH_SRC).toContain('behavior: reducedMotion() ? "auto" : "smooth"');
    expect(COACH_SRC).toContain('closest("details:not([open])")');
    // the page and a contained root both re-measure on any scroll
    expect(COACH_SRC).toContain('window.addEventListener("scroll", onMove, true)');
    expect(COACH_SRC).toContain('root?.addEventListener("scroll", onScroll, true)');
  });

  it("revealTarget: leaves a wholly shown target alone, scrolls a cut-off one, opens a fold", () => {
    const g = globalThis as Record<string, unknown>;
    const saved = { window: g.window, document: g.document, getComputedStyle: g.getComputedStyle };
    const body = { parentElement: null };
    const pane = {
      parentElement: body,
      scrollHeight: 2000,
      clientHeight: 500,
      closest: () => null,
      getBoundingClientRect: () => ({ top: 100, bottom: 600, height: 500, width: 600 }),
    };
    g.window = { innerHeight: 900, matchMedia: () => ({ matches: true }) };
    g.document = { body, documentElement: {} };
    g.getComputedStyle = (el: unknown) => ({ overflowY: el === pane ? "auto" : "visible" });
    try {
      const calls: unknown[] = [];
      const make = (top: number, parent: unknown) => ({
        parentElement: parent,
        getBoundingClientRect: () => ({ top, bottom: top + 30, height: 30, width: 200 }),
        scrollIntoView: (o: unknown) => calls.push(o),
      });
      const shown = make(200, pane);
      const scope = (els: unknown[]) => ({ querySelectorAll: () => els }) as unknown as ParentNode;
      expect(revealTarget(scope([shown]), "#a")).toEqual({ el: shown, scrolled: false });
      expect(calls).toEqual([]);
      const below = make(800, pane); // inside the window, below the pane's fold
      expect(revealTarget(scope([below]), "#a")?.scrolled).toBe(true);
      expect(calls).toEqual([{ block: "center", inline: "nearest", behavior: "auto" }]);
      // hidden in a closed <details>: the fold opens, then it is measured
      let open = false;
      const details = { open: false, parentElement: pane, closest: () => null };
      Object.defineProperty(details, "open", { get: () => open, set: (v) => (open = v) });
      const folded = {
        parentElement: { closest: (s: string) => (s === "details:not([open])" && !open ? details : null) },
        getBoundingClientRect: () => (open ? { top: 300, bottom: 330, height: 30, width: 200 } : { top: 0, bottom: 0, height: 0, width: 0 }),
        scrollIntoView: () => {},
      };
      (folded.parentElement as Record<string, unknown>).parentElement = pane;
      expect(revealTarget(scope([folded]), "#a")?.el).toBe(folded);
      expect(open).toBe(true);
      expect(revealTarget(scope([]), "#a")).toBeNull();
      expect(revealTarget(scope([shown]), "")).toBeNull();
    } finally {
      Object.assign(g, saved);
    }
  });

  it("sits above the open dialog and keeps its target clickable", () => {
    // .modal has no z-index; the layer is fixed, portalled to <body>, and only
    // the card takes pointer events.
    expect(COACH_SRC).toContain("createPortal(layer, document.body)");
    const css = import.meta.glob<string>("../components/onboarding/CoachTour.css", {
      query: "?raw",
      import: "default",
      eager: true,
    });
    const sheet = Object.values(css)[0];
    expect(sheet).toMatch(/\.coach-layer \{[^}]*z-index: 2500;[^}]*pointer-events: none;/);
    expect(sheet).toMatch(/\.coach-card \{[^}]*pointer-events: auto;/);
  });
});

describe("every exit marks the tour seen", () => {
  it("Skip, Esc and Done all call onClose; the host's onClose is closeCoachTour", () => {
    expect(COACH_SRC).toMatch(/className=\{"btn btn-ghost btn-sm " \+ c\("skip"\)\} onClick=\{onClose\}/);
    expect(COACH_SRC).toMatch(/e\.key === "Escape"[\s\S]{0,80}onClose\(\)/);
    expect(COACH_SRC).toContain("last ? onClose() : go(i + 1)");
    expect(COACH_SRC).toContain("onClose={closeCoachTour}");
  });

  it("closeCoachTour remembers the tour in the synced list, once", () => {
    storage.clear();
    useUi.setState({ coachTour: null, toursSeen: [] });
    useUi.getState().openCoachTour("welcome");
    expect(useUi.getState().coachTour).toEqual({ id: "welcome", step: 0 });
    useUi.getState().setCoachStep(2);
    expect(useUi.getState().coachTour?.step).toBe(2);
    useUi.getState().closeCoachTour();
    expect(useUi.getState().coachTour).toBeNull();
    expect(useUi.getState().toursSeen).toEqual(["welcome"]);
    expect(JSON.parse(storage.get("mf_tours_seen")!)).toEqual(["welcome"]);
    useUi.getState().openCoachTour("welcome");
    useUi.getState().closeCoachTour();
    expect(useUi.getState().toursSeen).toEqual(["welcome"]);
  });
});

describe("the top bar in the calm first hour", () => {
  it("nothing on the upper bar is drawn quiet: Schedule has no button there since 1.0 (T-019), so the rule went with it", () => {
    expect(TOPBAR_SRC).not.toContain("tb-quiet");
    expect(TOPBAR_SRC).not.toContain("useCalm");
    expect(CALM_SRC).not.toContain("topBarQuiet");
  });
});

