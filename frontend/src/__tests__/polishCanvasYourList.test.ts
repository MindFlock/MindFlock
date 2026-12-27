/** Visual fix round after wave 1.8: the Canvas bird's own lane, "Run it
 * again" on a failed stop, Your list's board height, where the notifications
 * nudge shows, and the sidebar foot on one line. */

import { describe, expect, it } from "vitest";
import { BIRD_LANE, BIRD_LANE_EMPTY, BIRD_W } from "../lib/skyGraph";
import { SPRITE_H, SPRITE_W } from "../components/flights/Bird";
import { ACTION_WORDS } from "../lib/stateWords";
import { actionWord } from "../words";
import { birdAction } from "../lib/stopEditing";
import { remedies } from "../components/flights/StopDialog";
import { NUDGE_VIEWS, shouldNudge } from "../components/setup/setupModel";
import { code, css, cssRule } from "./sourceText";

describe("the bird has its own lane between the task sentence and the stops", () => {
  const line = css("components/flights/SkyLine.css");
  const chain = css("components/flights/SkyChain.css");

  it("the lane holds the bird at its biggest (far out), its gap and its hover, clear of the sentence", () => {
    // The sprite's height at the chain's width, then SkyLine.css's zoom 1.35.
    expect(cssRule(line, ".skl .fl-bird-marker .fl-bird-big")).toContain("zoom: 1.35;");
    const h = ((BIRD_W * SPRITE_H) / SPRITE_W) * 1.35;
    // SkyChain.css stands it 6px over the stop; the hover lifts it 3px; the
    // far level of detail grows it up to 1.4×.
    expect(cssRule(chain, ".sky-chain .fl-bird-marker.sky-chain-bird")).toContain("transform: translate(-50%, calc(-100% - 6px));");
    expect(line).toContain("--sky-far-ui: clamp(1, calc(0.6 / var(--sky-z, 1)), 1.4);");
    const reach = (h + 6 + 3) * 1.4;
    expect(BIRD_LANE).toBeGreaterThanOrEqual(reach + 3);
    expect(BIRD_LANE).toBeLessThan(reach + 8);
  });

  it("the sentence keeps the lane under it, the same at every zoom", () => {
    const purpose = cssRule(line, ".skl-purpose");
    expect(purpose).toContain("margin: 0 0 var(--sky-bird-lane, " + BIRD_LANE + "px);");
    expect(purpose).toContain("height: 24px;");
    // A breath only when no bird is over the stops (judge 2 D11: a box is
    // as tall as its route needs).
    expect(code("components/flights/SkyLine.tsx")).toContain('"--sky-bird-lane": (bird ? BIRD_LANE : BIRD_LANE_EMPTY) + "px"');
    expect(BIRD_LANE_EMPTY).toBeLessThan(BIRD_LANE);
    // No sentence: the lane goes under a session lane's bar instead.
    expect(cssRule(line, ".skl-chainline.skl-frame:has(.sky-head-session) > .skl-bar.skl-frame-bar:not(:has(~ .skl-purpose))")).toContain("margin-bottom: var(--sky-bird-lane, " + BIRD_LANE + "px);");
  });

  it("the chain's bird is drawn at the width the lane was made for; the stops stay 96 px apart", async () => {
    expect(code("components/flights/SkyChain.tsx")).toContain("y={birdOn.y} size={BIRD_W}");
    const { PITCH_X } = await import("../lib/skyGraph");
    expect(PITCH_X).toBe(96);
  });
});

describe("a failed stop says Run it again", () => {
  it("the word comes from the words table", () => {
    expect(ACTION_WORDS.retry).toBe(actionWord("run-again"));
    expect(ACTION_WORDS.retry).toBe("Run it again");
  });

  it("the stop's dialog, the bird in hand and the stop's buttons say it", () => {
    const noop = () => {};
    expect(remedies({ onRetry: noop, onSkip: noop, primary: "retry" })[0]).toMatchObject({ key: "retry", label: "Run it again" });
    expect(birdAction("halted", true)).toMatchObject({ key: "retry", label: "Run it again" });
    for (const f of ["components/flights/FlightStrip.tsx", "components/outbox/WaitingRow.tsx", "components/todo/TodoRow.tsx", "components/behaviors/BehaviorsCard.tsx"]) {
      expect(code(f)).toContain("ACTION_WORDS.retry");
    }
    expect(code("components/flights/FlightStrip.tsx")).not.toMatch(/>\s*Retry\s*</);
  });
});

describe("Your list's board takes only the height it needs", () => {
  const ideas = css("components/work/ideasTab.css");

  it("no fixed height: its content's, at least 240px, and the page scrolls on to Ideas", () => {
    const board = cssRule(ideas, "#decisions-view:has(> #ideas-section) > .todo-body");
    expect(board).toContain("height: auto;");
    expect(board).toContain("min-height: 240px;");
    expect(board).not.toContain("vh");
    expect(cssRule(ideas, "#decisions-view:has(> #ideas-section) > .todo-body > .todo-list")).toContain("overflow-y: visible;");
    expect(cssRule(ideas, "#decisions-view.dc-has-board:has(> #ideas-section)")).toContain("overflow: auto;");
  });

  it("Ideas starts at the board's left edge", () => {
    expect(cssRule(ideas, "#decisions-view > #ideas-section")).toContain("padding-inline: 0;");
  });
});

describe("the notifications nudge waits for Needs you", () => {
  const base = { needs: 1, notif: "off", asked: false };

  it("asks on Needs you", () => {
    expect(NUDGE_VIEWS).toEqual(["decisions"]);
    expect(shouldNudge({ ...base, view: "decisions", dialog: null })).toBe(true);
  });

  it("waits on Terminals (its toast would cover the last pane's terminal, T-120), the Canvas, Routes and Reports, and while a dialog (Settings) is open", () => {
    expect(shouldNudge({ ...base, view: "grid", dialog: null })).toBe(false);
    expect(shouldNudge({ ...base, view: "sky", dialog: null })).toBe(false);
    expect(shouldNudge({ ...base, view: "routes", dialog: null })).toBe(false);
    expect(shouldNudge({ ...base, view: "reports", dialog: null })).toBe(false);
    expect(shouldNudge({ ...base, view: "decisions", dialog: "settings" })).toBe(false);
  });

  it("the chip passes the view and the open dialog, and asks again when they change", () => {
    const chip = code("components/setup/SetupChip.tsx");
    // Asked here, or for this person on any address (the synced mark).
    expect(chip).toContain("asked: nudgeAsked(readFlag(NUDGE_ASKED_KEY), toursSeen), view, dialog })");
    expect(chip).toContain("}, [needs, view, dialog, pulled, toursSeen]);");
    // The Dispatch panel counts as one: its writing box is in that corner.
    expect(chip).toContain('openDialog || (panel ? "dispatch" : null)');
    expect(chip).toContain("toastStore.dismiss(NUDGE_TOAST);");
  });
});

describe("the sidebar foot holds on one line", () => {
  it("Customize is an icon with its tooltip, like Recently closed and Favorites", () => {
    const foot = code("components/sidebar/FooterCustomize.tsx");
    expect(foot).toContain('<Tooltip label={CUSTOMIZE_TIP}>');
    expect(foot).toContain('aria-label="Customize"');
    expect(foot).toContain('className={btnClass("ghost", "sm") + " foot-icon"}');
    expect(foot).not.toMatch(/\/>\s*Customize/);
  });

  it("the chip keeps its words", () => {
    expect(code("components/setup/setupModel.ts")).toContain("Finish setting up");
  });
});
