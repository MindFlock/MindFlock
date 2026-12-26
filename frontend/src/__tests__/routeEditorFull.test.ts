/** A saved route has at most 40 stops (backend core/flights.py MAX_STEPS).
 *  At 40, "Add a stop" added a row the server then refused (400 "a route has
 *  at most 40 stops"): the row stayed on screen unsaved and the refusal
 *  showed at the top of the editor, out of view (the T-124 sweep). The
 *  editor now knows the limit: the adds are disabled with the reason, and an
 *  insert that would pass it is refused with the reason, before any save. */

import { describe, expect, it } from "vitest";
import { ROUTE_MAX_STOPS, stopsOverLimit } from "../components/routes/RouteEditor";
import { src } from "./sourceText";
import SERVER from "../../../backend/web/core/flights.py?raw";

const SRC = src("components/routes/RouteEditor.tsx");

describe("the route editor at 40 stops", () => {
  it("knows the server's limit", () => {
    expect(SERVER).toMatch(new RegExp("^MAX_STEPS = " + ROUTE_MAX_STOPS + "$", "m"));
  });

  it("says why an insert would pass it, and nothing below it", () => {
    expect(stopsOverLimit(39, 1)).toBe("");
    expect(stopsOverLimit(40, 1)).toBe("A route has at most 40 stops.");
    expect(stopsOverLimit(38, 4)).toBe("A route has at most 40 stops: this one has 38, and that adds 4.");
  });

  it("disables both adds when full and checks before inserting", () => {
    expect(SRC).toMatch(/className="re-plus-btn"[^>]*disabled=\{full\}/);
    expect(SRC).toMatch(/<Button variant="quiet" icon="plus" disabled=\{full\}/);
    const add = SRC.slice(SRC.indexOf("const addFromCatalog"), SRC.indexOf("const toggleStar"));
    expect(add).toContain("stopsOverLimit(");
    expect(add).toContain("setError(over)");
  });
});
