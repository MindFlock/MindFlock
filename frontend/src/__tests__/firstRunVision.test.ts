/// <reference types="vite/client" />
/** The vision round's first run: the picture in one breath (lib/onboarding,
 * docs/vocabulary.md) on the welcome card, Settings → Help → How MindFlock
 * works, the empty Sky (onboarding/SkyEmpty) and the empty Grid
 * (onboarding/GridEmpty); the tours in the vocabulary's words; and the Setup
 * chip that no longer says "2 of 3" beside a running agent. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import SKYVIEW_SRC from "../components/flights/SkyView.tsx?raw";
import GRID_SRC from "../components/grid/TerminalGrid.tsx?raw";
import GENERAL_SRC from "../components/settings/screens/General.tsx?raw";
import CHIP_SRC from "../components/setup/SetupChip.tsx?raw";
import VISION_CSS from "../components/onboarding/Vision.css?raw";
import PICTURE_SRC from "../components/onboarding/VisionPicture.tsx?raw";
import WELCOME_SRC from "../components/onboarding/WelcomeTour.tsx?raw";

vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})) }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const storage = new Map<string, string>();
(globalThis as Record<string, unknown>).localStorage = {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
};

const { VISION_BREATH, SKY_LINE, GRID_LINE, STOP_TEST, VISION_PARTS, OVERVIEW_EMPTY_LEAD, OVERVIEW_EMPTY_ACTION, OVERVIEW_EMPTY_DETAIL } = await import("../lib/onboarding");
const { VisionPicture } = await import("../components/onboarding/VisionPicture");
const { HowItWorks, HOW_IT_WORKS_TITLE } = await import("../components/onboarding/HowItWorks");
const { SkyEmpty, skyEmptyShows, SKY_EMPTY_TITLE } = await import("../components/onboarding/SkyEmpty");
const { GridEmpty } = await import("../components/onboarding/GridEmpty");
const { TOURS, TOUR_IDS } = await import("../lib/tours");
const { agentWorked, chipLabel, setupCount, showSetupChip, STEP_GROUP, STEP_ORDER, REQUIRED_STEPS } = await import(
  "../components/setup/setupModel"
);
const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");

const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/'/g, "&#x27;").replace(/"/g, "&quot;");
const withQuery = (el: ReturnType<typeof createElement>) =>
  renderToStaticMarkup(createElement(QueryClientProvider, { client: new QueryClient() }, el));

describe("the picture in one breath", () => {
  it("is docs/vocabulary.md's, word for word", () => {
    expect(VISION_BREATH.join(" ")).toBe(
      "MindFlock runs AI agents for you, several at once, side by side. " +
        "Each session is one agent on one task, on its own branch (its own copy of the code). " +
        "Its route is the steps the work goes through until it is merged — the agent, its checks, your OK, the pull request (PR). " +
        "Routes › Canvas shows every route at once, and what needs you."
    );
    expect(SKY_LINE).toBe(
      "Air traffic control for your agents — every piece of work in flight, the route it's cleared to fly, and the ones that need you."
    );
    expect(GRID_LINE).toBe("Inside the work — your sessions side by side, talk to the agents.");
    expect(STOP_TEST).toBe("A stop moves the work, checks the work, or asks you.");
  });

  it("is drawn in three parts: session → route → Needs you", () => {
    expect(VISION_PARTS.map((p) => p.title)).toEqual(["Session", "Route", "Needs you"]);
    const html = renderToStaticMarkup(createElement(VisionPicture));
    expect(html.match(/<svg class="vp-sketch"/g)).toHaveLength(3);
    expect(html.match(/→/g)).toHaveLength(2);
    for (const p of VISION_PARTS) expect(html).toContain(`data-part="${p.id}"`);
    expect(html).toContain('aria-label="A session is one agent;');
  });

  it("draws in currentColor and theme tokens only (light and dark)", () => {
    expect(PICTURE_SRC).not.toMatch(/(fill|stroke)="#/);
    const sheet = VISION_CSS.replace(/rgba\([^)]*\)/g, "");
    expect(sheet).not.toMatch(/#[0-9a-f]{3,8}\b/i);
    expect(sheet).toContain("currentColor");
    expect(sheet).toContain("var(--accent)");
  });

  it("the picture is How it works' now; the welcome card is the landing card in the corner (SPEC §10.1)", () => {
    expect(WELCOME_SRC).not.toContain("<VisionPicture />");
    expect(WELCOME_SRC).toContain("{BIRD_TITLE}");
    expect(WELCOME_SRC).toContain("FIRST_RUN_WELCOME_LINE");
  });
});

describe("How MindFlock works (Settings → Help)", () => {
  it("replays the picture: the sketch, the breath, the Overview and Grid lines, the stop test", () => {
    const html = renderToStaticMarkup(createElement(HowItWorks, { open: true, onClose: () => {}, portal: false }));
    expect(html).toContain('id="how-it-works"');
    expect(html).toContain(`>${HOW_IT_WORKS_TITLE}<`);
    expect(html).toContain('class="vision-picture"');
    expect(html).toContain("<b>MindFlock runs AI agents for you, several at once, side by side.</b>");
    expect(html).toContain(esc("air traffic control for your agents"));
    expect(html).toContain("inside the work");
    expect(html).toContain("Ctrl+Y");
    expect(html).toContain(STOP_TEST);
    expect(html).toContain(">Got it<");
  });

  it("closed renders nothing", () => {
    expect(renderToStaticMarkup(createElement(HowItWorks, { open: false }))).toBe("");
  });

  it("sits under Help, after Show the welcome again, and mounts its own card", () => {
    const help = GENERAL_SRC.slice(GENERAL_SRC.indexOf("function Help() {"));
    expect(help).toContain('title="Help"');
    expect(help.indexOf("{SHOW_WELCOME_AGAIN}")).toBeGreaterThan(-1);
    expect(help.indexOf("{HOW_IT_WORKS_TITLE}")).toBeGreaterThan(help.indexOf("{SHOW_WELCOME_AGAIN}"));
    // No tour list to replay (SPEC §10.3): the welcome is the only tour.
    expect(help).not.toContain("Replay a tour");
    expect(help).toContain("onClick={openHowItWorks}");
    expect(help).toContain("<HowItWorks />");
  });
});

describe("the empty Overview", () => {
  it("shows the calm card only on an empty, unfiltered sky with nothing arriving", () => {
    expect(skyEmptyShows({ blank: true, waiting: 0 })).toBe(true);
    expect(skyEmptyShows({ blank: true, waiting: 2 })).toBe(false);
    expect(skyEmptyShows({ blank: false, waiting: 0 })).toBe(false);
  });

  it("says what the Overview is for, with New session and Add a ticket source", () => {
    const html = withQuery(createElement(SkyEmpty, { blank: true, className: "sky-empty muted" }, "plain line"));
    expect(html).toContain('class="sky-empty-card"');
    expect(html).toContain('data-no-drag=""');
    expect(html).toContain(SKY_EMPTY_TITLE);
    // Two layers (E09): the plain line and the way in first, then ONE precise
    // sentence; the air-traffic line stays out of the empty state.
    expect(html).toContain(esc(OVERVIEW_EMPTY_LEAD));
    expect(html).toContain(esc(OVERVIEW_EMPTY_ACTION));
    expect(html).toContain(esc(OVERVIEW_EMPTY_DETAIL));
    expect(html.indexOf(esc(OVERVIEW_EMPTY_LEAD))).toBeLessThan(html.indexOf(esc(OVERVIEW_EMPTY_DETAIL)));
    expect(html).not.toContain(esc(SKY_LINE));
    expect(OVERVIEW_EMPTY_DETAIL).toMatch(/branch.*route.*the PR\.$/);
    expect(html).toContain('class="vision-picture is-compact"');
    expect(html).toContain(">New session<");
    expect(html).toContain(">Add a ticket source<");
    expect(html).not.toContain("Connect a source in Incoming work");
    expect(html).not.toContain("plain line");
  });

  it("otherwise draws the plain line it was handed (a filter, Needs you, This session)", () => {
    const html = withQuery(createElement(SkyEmpty, { blank: false, className: "sky-empty muted" }, "Nothing needs you."));
    expect(html).toBe('<p class="sky-empty muted" role="status">Nothing needs you.</p>');
    expect(withQuery(createElement(SkyEmpty, { blank: false, className: "x" }, ""))).toBe("");
  });

  it("SkyView mounts it in both layouts, blank only with no sessions on an unfiltered sky", () => {
    expect(SKYVIEW_SRC).toContain('import { SkyEmpty } from "../onboarding/SkyEmpty";');
    expect(SKYVIEW_SRC.match(/<SkyEmpty blank=\{blank\}/g)).toHaveLength(2);
    expect(SKYVIEW_SRC).toContain(
      // Round 21: This session too (no dead end), unless a session it can't show is focused;
      // pass 5: or a route with no session is there, hidden by This session.
      'const blank = lines.length === 0 && !query && mode !== "perched" && noSessions && !(mode === "one" && focused) && !groundedHidden;'
    );
    expect(SKYVIEW_SRC).toContain("const noSessions = instQ.data !== undefined && instQ.data.length === 0;");
  });
});

describe("the empty Grid", () => {
  // SPEC §3.1 (T-027, T-053): the resting flock, one line (the loop), the
  // loop as three cards with a button each, and New session.
  it("shows the resting flock, the loop in one line, its three cards, and New session", async () => {
    const { GRID_EMPTY_LINE } = await import("../components/onboarding/GridEmpty");
    const html = renderToStaticMarkup(createElement(GridEmpty));
    expect(html).toContain("No sessions yet");
    expect(html).toContain("ui-empty-flock");
    expect(html).toContain(GRID_EMPTY_LINE);
    expect(GRID_EMPTY_LINE).toBe("Work comes in, flies a route, and stops at Needs you when it needs you.");
    expect(html.match(/<button/g)?.length).toBe(4);
    for (const w of [" Comes in</b>", " Flies a route</b>", " Stops at Needs you</b>", "Connect a source", "See the routes", "Open Needs you"])
      expect(html, w).toContain(w);
    expect(html.indexOf("Comes in")).toBeLessThan(html.indexOf("Flies a route"));
    expect(html.indexOf("Flies a route")).toBeLessThan(html.indexOf("Stops at Needs you"));
    expect(html).toContain(">New session<");
    expect(GRID_SRC).toContain("{noneAtAll ? <GridEmpty firstDay={config?.onboarded === false} /> :");
  });

  it("a new install's empty Grid is one line and the way back to Home, never the loop's cards", async () => {
    const { GRID_FIRST_LINE } = await import("../components/onboarding/GridEmpty");
    const html = renderToStaticMarkup(createElement(GridEmpty, { firstDay: true }));
    expect(html).toContain("No sessions yet");
    expect(html).toContain(GRID_FIRST_LINE);
    expect(html.match(/<button/g)?.length).toBe(1);
    expect(html).toContain(">Open Home<");
    expect(html).not.toContain("Comes in");
  });

  it("says No open sessions, not No sessions yet, once one was closed", async () => {
    const { gridEmptyTitle } = await import("../components/onboarding/GridEmpty");
    expect(gridEmptyTitle(0)).toBe("No sessions yet");
    expect(gridEmptyTitle(1)).toBe("No open sessions");
    const { queryClient } = await import("../state/queries");
    queryClient.setQueryData(["recently-closed"], [{ id: "c1", title: "recipe-box", exists: true }]);
    try {
      for (const firstDay of [false, true]) {
        const html = renderToStaticMarkup(createElement(GridEmpty, { firstDay }));
        expect(html).toContain("No open sessions");
        expect(html).not.toContain("No sessions yet");
      }
    } finally {
      queryClient.removeQueries({ queryKey: ["recently-closed"] });
    }
  });
});

describe("every tour speaks the vocabulary", () => {
  it("no retired word in any tour's copy", () => {
    for (const id of TOUR_IDS) {
      for (const s of TOURS[id].steps) {
        // the Sky's one-liner is a phrase ("work in flight", "cleared to fly"), not a noun
        const copy = (s.title + " " + s.body).replaceAll("work in flight", "");
        for (const w of ["chain", "flyway", "perch", "Perched", "Fast-track", "block", "tile", "flight", "canvas", "inbox", "preset"])
          expect(copy, `${id}: ${s.title}`).not.toMatch(new RegExp("\\b" + w + "\\b", "i"));
        expect(copy, `${id}: ${s.title}`).not.toMatch(/\bFly\b/);
      }
    }
  });

  it("the one tour is three steps (SPEC §10.1: About this page, Needs you, + New)", () => {
    expect(TOUR_IDS).toEqual(["welcome"]);
    expect(TOURS.welcome.steps).toHaveLength(3);
  });
});

describe("the Setup chip never says 2 of 3 beside a running agent", () => {
  function status(done: string[]) {
    const steps = STEP_ORDER.map((id) => ({
      id,
      title: id,
      required: REQUIRED_STEPS.includes(id),
      group: STEP_GROUP[id],
      done: done.includes(id),
      at: null,
      skipped: false,
      status: done.includes(id) ? "done" : "todo",
    }));
    const counted = steps.filter((s) => s.group !== "later");
    const todo = counted.filter((s) => s.status === "todo");
    return {
      steps,
      summary: {
        done: counted.length - todo.length,
        total: counted.length,
        required_done: steps.filter((s) => s.required).every((s) => s.done),
        complete: todo.length === 0,
        next: todo[0]?.id || "",
      },
      doctor: null,
      tailscale: null,
      logins: [],
      default_provider: "claude",
      report: "",
    };
  }

  it("an agent at work is proof the required steps are done", () => {
    expect(agentWorked([{ activity: "idle" }, { activity: "working" }])).toBe(true);
    expect(agentWorked([{ activity: "idle" }])).toBe(false);
    expect(agentWorked(undefined)).toBe(false);
    const stale = status(["tools"]); // the sign-in happened in the session's terminal
    expect(chipLabel(stale)).toBe("Setup · 4: finish setting up");
    expect(chipLabel(stale, true)).toBe("Setup · 3: finish setting up");
    expect(setupCount(stale, true)).toEqual({ done: 3, total: 3, optional: 2 });
  });

  it("the chip then stays only for optional steps", () => {
    const stale = status(["tools"]);
    expect(showSetupChip({ sessions: 1, status: stale, onboarded: true, worked: true })).toBe(true);
    const onlyRequiredLeft = status(["tools", "github", "tracker"]);
    expect(showSetupChip({ sessions: 1, status: onlyRequiredLeft, onboarded: true })).toBe(true);
    expect(showSetupChip({ sessions: 1, status: onlyRequiredLeft, onboarded: true, worked: true })).toBe(false);
  });

  it("the chip re-reads the checklist with a doctor re-probe the first time an agent works", () => {
    expect(CHIP_SRC).toContain("const workingNow = agentWorked(instances);");
    expect(CHIP_SRC).toMatch(/setWorked\(true\);\s*void refreshSetup\(true\);/);
    expect(CHIP_SRC).toContain("worked: worked || workingNow");
    expect(CHIP_SRC).toContain("chipLabel(status, worked || workingNow)");
  });
});
