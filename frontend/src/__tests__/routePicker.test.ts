/** The route picker (T-040, SPEC §7.3): one picker of your starred routes,
 * the same everywhere.
 *
 * What is pinned: the chips are Just the agent (0) then the starred routes in
 * their `order` (1, 2, 3…), the same numbers whoever asks (rows drawn from
 * `routePickerItems` carry the chips' digits); the rest go under More; the
 * preview is the stop glyphs + "5 stops · asks you once, at green CI" for
 * Ship it; Just the agent says nothing ships; the SSR markup is ui/ChipPicker's
 * radio group with the picked chip checked.
 * The vitest environment is node: components render through react-dom/server. */

import { createElement as h } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import {
  JUST_THE_AGENT,
  RoutePickerView,
  routePickerItems,
  routePreview,
  starredRoutes,
  stopCount,
} from "../components/routes/RoutePicker";
import { DOCS, PLANS, SHIP_IT, TICKET, plan, step } from "../components/routes/routePickerFixtures";

const noop = () => {};
const html = (el: ReturnType<typeof h>) => renderToStaticMarkup(el);

describe("the chips", () => {
  it("are Just the agent (0) then the starred routes in their order (1, 2, 3)", () => {
    const { chips, more } = routePickerItems(PLANS);
    expect(chips.map((c) => [c.label, c.digit])).toEqual([
      ["Just the agent", 0],
      ["Ship it", 1],
      ["Ticket to merge", 2],
      ["Docs review", 3],
    ]);
    expect(chips[0].id).toBe(JUST_THE_AGENT);
    // Your own routes come first in More, then the built-in ones (newcomer
    // judge 4, finding 10).
    expect(more.map((m) => m.label)).toEqual(["Nightly chores", "Pull request"]);
    expect(more.every((m) => m.digit === undefined)).toBe(true);
  });

  it("are the same whatever order the routes arrive in", () => {
    const a = routePickerItems(PLANS).chips.map((c) => [c.id, c.digit]);
    const b = routePickerItems([...PLANS].reverse()).chips.map((c) => [c.id, c.digit]);
    expect(b).toEqual(a);
  });

  it("number by place, so a gap in `order` leaves no gap in the digits", () => {
    const got = starredRoutes([{ ...SHIP_IT, order: 4 }, { ...TICKET, order: 9 }, { ...DOCS, order: 0 }]);
    expect(got.map((p) => p.name)).toEqual(["Ship it", "Ticket to merge", "Docs review"]);
    const { chips } = routePickerItems(got);
    expect(chips.map((c) => c.digit)).toEqual([0, 1, 2, 3]);
  });

  it("hold at most nine starred routes", () => {
    const many = Array.from({ length: 12 }, (_, i) => plan("p" + i, "R" + String(i).padStart(2, "0"), [step("s1", "agent", "A")], { starred: true, order: i + 1 }));
    const { chips, more } = routePickerItems(many);
    expect(chips).toHaveLength(10);
    expect(chips[9].digit).toBe(9);
    expect(more.map((m) => m.label)).toEqual(["R09", "R10", "R11"]);
  });

  it("are only Just the agent before the routes load", () => {
    expect(routePickerItems(null).chips.map((c) => c.label)).toEqual(["Just the agent"]);
    expect(routePickerItems(undefined).more).toEqual([]);
  });

  it("say each route's stop count", () => {
    const { chips } = routePickerItems(PLANS);
    expect(chips[1].detail).toBe("5 stops");
    expect(stopCount(1)).toBe("1 stop");
  });
});

describe("the preview", () => {
  it("for Ship it: its five glyphs and '5 stops · asks you once, at green CI'", () => {
    const p = routePreview("p_ship", PLANS)!;
    expect(p.text).toBe("5 stops · asks you once, at green CI");
    expect(p.glyphs).toHaveLength(5);
    expect(p.glyphs[0].glyph).toBe("stop-agent");
    expect(p.glyphs.map((g) => g.title)).toEqual(["Agent works", "Run the tests", "Second opinion", "Open a PR", "Wait for green CI"]);
  });

  it("for Just the agent: nothing ships", () => {
    expect(routePreview(JUST_THE_AGENT, PLANS)!.text).toBe("1 stop · the agent works and stops; nothing ships");
    expect(routePreview(null, PLANS)!.text).toMatch(/nothing ships/);
  });

  it("for a route an older server sends without a sentence: the stops alone", () => {
    expect(routePreview("p_x", [plan("p_x", "X", [step("s1", "agent", "A"), step("s2", "test", "T")])])!.text).toBe("2 stops");
  });

  it("is nothing for a route it does not know", () => {
    expect(routePreview("p_gone", PLANS)).toBeNull();
  });
});

describe("markup", () => {
  it("is ui/ChipPicker: a radio group with the picked route checked, More, and the preview", () => {
    const out = html(h(RoutePickerView, { value: "p_ship", onChange: noop, plans: PLANS }));
    expect(out).toContain('role="radiogroup"');
    expect(out).toContain('aria-label="Route"');
    expect(out).toMatch(/aria-checked="true"[^>]*aria-keyshortcuts="1"/);
    expect(out).toMatch(/aria-checked="false"[^>]*aria-keyshortcuts="0"/);
    expect(out).toContain("More");
    expect(out).toContain("5 stops · asks you once, at green CI");
    expect(out).toContain('aria-label="Agent works, Run the tests, Second opinion, Open a PR, Wait for green CI"');
    expect((out.match(/class="mf-icon/g) || []).length).toBeGreaterThanOrEqual(5);
  });

  it("a route from More shows as the More chip's words", () => {
    const out = html(h(RoutePickerView, { value: "p_night", onChange: noop, plans: PLANS }));
    expect(out).toContain("Nightly chores");
    expect(out).toContain("2 stops · never asks you unless it fails");
  });

  it("leaves the preview out when asked", () => {
    const out = html(h(RoutePickerView, { value: "p_ship", onChange: noop, plans: PLANS, noPreview: true }));
    expect(out).not.toContain("ui-cpick-preview");
  });
});
