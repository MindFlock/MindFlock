/** Find a session (lib/sessionFinder): the quick switcher that replaced the
 * rail's "Filter by name or branch…" box.
 *
 * Pinned: what it matches on (name, branch, task, device — every word must
 * hit), how it ranks (name before branch before task before device; ties
 * keep the rail's order), the empty query (needs you first), the row's second
 * line, how "/" and the rail's button open it, and that the filter box is
 * gone from the rail. */

import { describe, expect, it, vi } from "vitest";
import keymapSrc from "../lib/keymap.ts?raw";
import { code } from "./sourceText";
import sidebarSrc from "../components/sidebar/Sidebar.tsx?raw";
import findSrc from "../components/sidebar/RailFind.tsx?raw";
import paletteSrc from "../components/omnibox/TopBox.tsx?raw";

vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { findSessions, finderManyDevices, finderSub, openSessionFinder, usePaletteScope, resetPaletteScope } = await import(
  "../lib/sessionFinder"
);
const { useUi } = await import("../state/store");
type FinderRow = import("../lib/sessionFinder").FinderRow;

const ROWS: FinderRow[] = [
  { title: "api-auth", name: "api-auth", branch: "feat/reset-password", task: "Add a password reset flow", device: "rig", here: true },
  { title: "billing", name: "billing-export", branch: "feat/csv", task: "Export invoices as CSV", device: "rig", here: true },
  { title: "laptop::docs", name: "docs-refresh", branch: "docs/start", task: "Rewrite the getting-started guide", device: "laptop" },
  { title: "laptop::api-docs", name: "api-docs", branch: "main", task: "Document the auth API", device: "laptop" },
];
const names = (r: FinderRow[]) => r.map((x) => x.name);

describe("findSessions", () => {
  it("finds by name, branch, task and device", () => {
    expect(names(findSessions(ROWS, "billing"))).toEqual(["billing-export"]);
    expect(names(findSessions(ROWS, "csv"))).toEqual(["billing-export"]);
    expect(names(findSessions(ROWS, "getting-started"))).toEqual(["docs-refresh"]);
    expect(names(findSessions(ROWS, "laptop"))).toEqual(["docs-refresh", "api-docs"]);
  });

  it("needs every word to hit somewhere in the row", () => {
    expect(names(findSessions(ROWS, "laptop api"))).toEqual(["api-docs"]);
    expect(findSessions(ROWS, "laptop billing")).toEqual([]);
  });

  it("ranks the name before the branch, the task and the device", () => {
    // "api-auth" and "api-docs" are named api…; "Document the auth API" only says it.
    expect(names(findSessions(ROWS, "api"))).toEqual(["api-auth", "api-docs"]);
    // "auth": a name word beats a task mention.
    expect(names(findSessions(ROWS, "auth"))).toEqual(["api-auth", "api-docs"]);
    // "docs": a name prefix first, then a word inside a name.
    expect(names(findSessions(ROWS, "docs"))).toEqual(["docs-refresh", "api-docs"]);
  });

  it("is case-blind and keeps the rail's order on a tie", () => {
    expect(names(findSessions(ROWS, "FEAT"))).toEqual(["api-auth", "billing-export"]);
  });

  it("lists everything for an empty query, the ones that need you first", () => {
    expect(names(findSessions(ROWS, "  "))).toEqual(names(ROWS));
    expect(names(findSessions(ROWS, "", ["laptop::api-docs", "billing"]))).toEqual([
      "api-docs",
      "billing-export",
      "api-auth",
      "docs-refresh",
    ]);
  });

  it("says device · branch · task under the name — no device for one here", () => {
    expect(finderSub(ROWS[2])).toBe("laptop · docs/start · Rewrite the getting-started guide");
    expect(finderSub(ROWS[0])).toBe("feat/reset-password · Add a password reset flow");
    expect(finderSub({ title: "x", name: "x" })).toBe("");
  });

  it("m11: names every row's device once more than one is known — \"This device\" for a session here", () => {
    expect(finderManyDevices(ROWS)).toBe(true);
    expect(finderManyDevices(ROWS.filter((r) => r.here))).toBe(false);
    expect(finderSub(ROWS[0], true)).toBe("This computer · feat/reset-password · Add a password reset flow");
    expect(finderSub(ROWS[2], true)).toBe("laptop · docs/start · Rewrite the getting-started guide");
    // One device: nothing to tell apart.
    expect(finderSub(ROWS[0], false)).toBe("feat/reset-password · Add a password reset flow");
    // The top box passes it.
    expect(paletteSrc).toContain("sub: finderSub(r, many) || undefined,");
  });
});

describe("opening it", () => {
  it("opens the palette in its sessions mode; again closes it; closing resets the mode", () => {
    useUi.getState().closeDialog();
    resetPaletteScope();
    openSessionFinder();
    expect(useUi.getState().openDialog).toBe("palette");
    expect(usePaletteScope.getState().scope).toBe("sessions");
    openSessionFinder();
    expect(useUi.getState().openDialog).toBe(null);
    resetPaletteScope();
    expect(usePaletteScope.getState().scope).toBe("all");
  });

  it("switches an open full palette to the finder", () => {
    useUi.getState().openDialogFor("palette");
    openSessionFinder();
    expect(useUi.getState().openDialog).toBe("palette");
    expect(usePaletteScope.getState().scope).toBe("sessions");
    useUi.getState().closeDialog();
    resetPaletteScope();
  });

  it('"/" opens it (never from a text field, a terminal or behind a dialog)', () => {
    const src = keymapSrc as string;
    const at = src.indexOf('key: "/",');
    const entry = src.slice(at, src.indexOf("},\n  {", at));
    expect(entry).toContain('id: "filter"');
    expect(entry).toContain('help: ["Navigation", "/", "The top box, to find a session — by name, branch, task or computer"]');
    expect(entry).toContain("isEditingTarget(document.activeElement)");
    expect(entry).toContain("!overlayOpen()");
    expect(entry).toContain("run: () => openSessionFinder()");
  });

  it("the rail's head row has a Find button showing the key, and the order ⇅", () => {
    const src = findSrc as string;
    expect(src).toContain('id="rail-find"');
    expect(src).toContain("onClick={() => openSessionFinder()}");
    expect(src).toContain('usableShortcuts("filter")');
    expect(src).toContain("<RailSortToggle />");
  });

  it("the top box opened to find lists every session, the ones that need you first, and opens the one picked", () => {
    const src = paletteSrc as string;
    expect(src).toContain('if (scope === "sessions") {');
    expect(src).toContain('findSessions(sessions, "", needsYouNow())');
    expect(src).toContain("run: () => selectSession(r.title, { open: true })");
    expect(code("components/palette/CommandPalette.tsx")).toContain('label: "Find a session…"');
  });
});

describe("the rail has no text filter box", () => {
  it("mounts the 1.0 head (Sessions N · sort · filter by state, agent, computer, route), not a filter box", () => {
    const src = sidebarSrc as string;
    // SPEC §5.2: finding by name is Find a session… (the palette, above).
    expect(src).toContain("<SidebarHead sessions={allListed} shown={listed.length} />");
    expect(src).toContain("allListed.filter((i) => railFilterPass(i, railFilter))");
    expect(src).not.toContain("SessionFilter");
    expect(src).not.toContain("matchesFilter");
    expect(src).not.toContain("ui.filter");
  });
});
