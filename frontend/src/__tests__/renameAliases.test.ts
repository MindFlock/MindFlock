/** The usability-study renames (ux-lab Orla A/B, E04 and E05): Intake →
 * Incoming work, Sky → Overview, Grid → Terminals. Labels only — the old
 * words stay findable: the palette still finds each place by its old name,
 * the tooltips say it once ("Overview (was Sky)"), and the ids, hash routes
 * and saved `view` values keep the old names so links and layouts survive. */

import { describe, expect, it, vi } from "vitest";

vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})) }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { buildPaletteActions } = await import("../components/palette/CommandPalette");
const { rankActions } = await import("../components/palette/paletteRank");
const { VIEWS, VIEW_WAS, viewLabel, viewPhrase, viewTitleName } = await import("../lib/viewMode");
const { INTAKE_TITLE } = await import("../components/intake/vocab");
const { useUi } = await import("../state/store");

/** A keymap host whose every method does nothing: the palette only builds
 * rows here, it never runs them. */
const host = new Proxy({}, { get: () => () => undefined }) as never;

function top(query: string): string[] {
  const acts = buildPaletteActions({ config: undefined, host, extensions: undefined });
  return rankActions(acts, query).map((a) => a.label);
}

describe("the new names", () => {
  it("views: Terminals, Routes, Needs you — under the old ids; the Overview is Routes' Canvas", () => {
    expect(VIEWS).toEqual(["grid", "routes", "decisions"]);
    expect(VIEWS.map(viewLabel)).toEqual(["Terminals", "Routes", "Needs you"]);
    expect(viewLabel("sky")).toBe("Canvas");
    expect(viewPhrase("sky")).toBe("the Canvas");
    expect(viewPhrase("grid")).toBe("Terminals");
  });

  it("each renamed view's tooltip head says its old name once (SPEC §14.4)", () => {
    expect(VIEW_WAS).toEqual({ sky: "the Overview", decisions: "Decisions" });
    expect(viewTitleName("sky")).toBe("Canvas (was the Overview)");
    expect(viewTitleName("decisions")).toBe("Needs you (was Decisions)");
    expect(viewTitleName("grid")).toBe("Terminals");
  });

  it("the top bar's Incoming work tooltip names the old word and where work comes from", () => {
    expect(INTAKE_TITLE.startsWith("Incoming work (was Intake) — ")).toBe(true);
    expect(INTAKE_TITLE).toContain("from your tracker or GitHub");
    expect(INTAKE_TITLE.match(/Intake/g)).toHaveLength(1);
  });
});

describe("the palette finds them by the old words", () => {
  it('"intake" finds Incoming work first, and its tabs', () => {
    useUi.setState({ view: "grid" });
    const rows = top("intake");
    expect(rows[0]).toBe("Incoming work…");
    for (const tab of ["Incoming work: Tickets", "Incoming work: GitHub PRs", "Incoming work: GitHub issues", "Incoming work: Auto-start"])
      expect(rows).toContain(tab);
  });

  it('"incoming" finds it by its new name too', () => {
    expect(top("incoming")[0]).toBe("Incoming work…");
  });

  it('"sky" and "overview" find the Canvas from Terminals', () => {
    useUi.setState({ view: "grid" });
    // The Canvas's other rows (its tour, its guide) share the word: the
    // switch is among the first few.
    expect(top("sky").slice(0, 3)).toContain("Go to the Canvas (Routes)");
    expect(top("overview").slice(0, 3)).toContain("Go to the Canvas (Routes)");
  });

  it('"grid" finds Terminals from the Canvas', () => {
    useUi.setState({ view: "sky" });
    expect(top("grid").slice(0, 3)).toContain("Go to Terminals");
    expect(top("terminals").slice(0, 3)).toContain("Go to Terminals");
    useUi.setState({ view: "grid" });
  });
});
