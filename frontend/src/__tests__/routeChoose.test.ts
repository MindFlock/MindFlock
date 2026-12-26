/** Routes are easy to choose (first-time judge, finding 8): the picker shows
 * under each name what the route does (the "What it does" sentence of
 * Routes › Saved), a route has one definition everywhere (the words
 * table's, About this page's), and "Just the agent" carries no bare 0. */

import { describe, expect, it } from "vitest";
import { JUST_THE_AGENT_DOES, routePickerItems } from "../components/routes/RoutePicker";
import { PLANS, SHIP_IT } from "../components/routes/routePickerFixtures";
import { routeDoes } from "../lib/routeDoes";
import { pickerRank } from "../components/ui/Picker";
import PICKER_SRC from "../components/ui/Picker.tsx?raw";
import { switchEntries } from "../components/grid/PaneRouteStrip";
import { ROUTE_SAYS } from "../components/dialogs/newSession/startWords";
import { NO_SAVED_ROUTES } from "../components/flights/StopShelf";
import { pageWords } from "../words";
import type { MenuItem } from "../components/ui/Menu";
import PICKER_CSS from "../components/routes/routePicker.css?raw";
import EDITOR_SRC from "../components/routes/RouteEditor.tsx?raw";

describe("what each route does, under its name", () => {
  it("every route in the picker (chips and More) carries its What it does sentence", () => {
    const { chips, more } = routePickerItems(PLANS);
    for (const it of [...chips.slice(1), ...more]) {
      const plan = PLANS.find((p) => p.id === it.id)!;
      expect(it.sub).toBe(routeDoes(plan));
      expect(it.sub).toBeTruthy();
    }
  });
  it("the More list draws it as the row's second line, and the search finds it", () => {
    expect(PICKER_SRC).toContain('{it.sub ? <span className="mf-mrow-sub2">{it.sub}</span> : null}');
    expect(PICKER_SRC).toContain('(e.item.sub ? " has-sub" : "")');
    expect(pickerRank({ id: "x", label: "Bot PR", sub: "Opens a PR for a bot's change." }, "bot's change")).toBe(4);
  });
  it("the tile's switch menu says what each does too, Just the agent included", () => {
    const rows = switchEntries({ current: null, plans: PLANS }, () => {}, () => {}).filter((e): e is MenuItem => e.kind !== "group");
    expect(rows[0]).toMatchObject({ label: "Just the agent", sub: JUST_THE_AGENT_DOES });
    expect(rows.find((r) => r.label === SHIP_IT.name)?.sub).toBe(routeDoes(SHIP_IT));
  });
});

describe("no bare 0", () => {
  it("the route chips' digits show only while the chips have focus (when digits pick, SPEC §7.3)", () => {
    expect(PICKER_CSS).toMatch(/\.rpick \.ui-cpick-chips:not\(:focus-within\) \.ui-chip-n \{\s*display: none;/);
  });
});

describe("one definition of a route", () => {
  const about = pageWords("routes").for;
  it("New's Route row says the About text, not its own", () => {
    expect(about).toMatch(/^A route is a list of stops a session goes through by itself/);
    expect(ROUTE_SAYS).toBe("A list of stops a session goes through by itself: write the code, run the tests, open a pull request, and so on.");
    expect(ROUTE_SAYS).not.toContain("The steps after the agent is done");
  });
  it("Routes › Saved's empty page and the Canvas shelf say the same", () => {
    expect(EDITOR_SRC).toContain("line={pageWords(\"routes\").for}");
    expect(NO_SAVED_ROUTES).toContain("a route is a list of stops a session goes through by itself");
  });
});
