// The 1.0 sidebar (SPEC §5.2, §5.3; T-021): the row's status icon and its
// words, the hover card's place, the head's filter, the footer, the Alt index.
import { describe, expect, it, vi } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClientProvider } from "@tanstack/react-query";
import type { Instance } from "../api/types";
import { queryClient } from "../state/queries";
import type { SessionState } from "../lib/sessionState";
import { deriveSessionState } from "../lib/sessionState";
import { failedCount, rowAria, rowStatus, statusTip } from "../components/sidebar/rowStatus";
import { ROW_CARD_DELAY, rowCardPlace } from "../components/sidebar/RowCard";
import { filterActive, filterStateOf, headCount, NO_FILTER, railFilterPass, toggleFilter } from "../components/sidebar/SidebarHead";
import { SidebarFooter } from "../components/sidebar/SidebarFooter";
import { DEFAULT_VISIBLE_BARS, defaultHiddenBars } from "../components/sidebar/barDefs";
import ROW_SRC from "../components/sidebar/SidebarRow.tsx?raw";
import ROW_CSS from "../components/sidebar/SidebarRow.css?raw";

vi.mock("../lib/keymap", async (orig) => ({ ...((await orig()) as object), isEditingTarget: () => false }));

const inst = (o: Partial<Instance>): Instance =>
  ({ title: "s", status: "running", stage: "agent", activity: "idle", program: "claude", ...o }) as unknown as Instance;
const st = (o: Partial<Instance>) => rowStatus(inst(o), deriveSessionState(inst(o)));
/** A state the row reads, for the route reasons (flights drive them). */
const ssOf = (o: Partial<SessionState>): SessionState => ({ ...deriveSessionState(inst({})), ...o }) as SessionState;

describe("rowStatus: one icon, a word and one detail; line 2 while it needs you", () => {
  it("billing-export: amber Asks you · wants to run uv add redis; line 2 asks", () => {
    const s = st({
      title: "billing-export",
      activity: "clarify",
      asking: { kind: "dialog", select: false, text: "Bash command", dialog: { command: "uv add redis" } },
    } as unknown as Partial<Instance>);
    expect(s.icon).toBe("st-asks");
    expect(s.tip).toBe("Asks you · wants to run uv add redis");
    expect(s.line).toBe("Allow uv add redis?");
    expect(s.needsYou).toBe(true);
    expect(rowAria("billing-export", s, "Codex")).toBe("billing-export, asks you: wants to run uv add redis, Codex");
  });

  it("a permission with no command never shows the ask's raw screen text", () => {
    const s = st({ activity: "clarify", asking: { kind: "dialog", select: false, text: "ancel" } } as unknown as Partial<Instance>);
    expect(s.icon).toBe("st-asks");
    expect(s.line).toBe("Wants your permission");
    expect(s.tip).not.toContain("ancel");
  });

  it("a question: its own words on line 2", () => {
    const s = st({ activity: "clarify", asking: { kind: "dialog", select: true, text: "Which database should it use?" } } as unknown as Partial<Instance>);
    expect(s.icon).toBe("st-asks");
    expect(s.line).toBe("Which database should it use?");
  });

  it("a route: paused before a step, a step that failed with its count", () => {
    const paused = rowStatus(inst({ flight: { id: "f", state: "paused", step: { title: "Push" } } } as never), ssOf({ state: "needs_you", reason: "flight_paused" }));
    expect(paused.icon).toBe("st-paused");
    expect(paused.tip).toBe("Paused before Push");
    expect(paused.line).toBe("Paused before Push");
    const halted = rowStatus(
      inst({ flight: { id: "f", state: "halted", reason: "2 failed, 40 passed", step: { title: "Run tests" } } } as never),
      ssOf({ state: "needs_you", reason: "flight_halted" }),
    );
    expect(halted.icon).toBe("st-failed");
    expect(halted.line).toBe("2 tests failed");
    expect(halted.tip).toBe("Failed · Run tests, 2 tests failed");
  });

  it("working, idle, landed: calm, no line of their own", () => {
    expect(st({ activity: "working" })).toMatchObject({ icon: "st-working", tip: "Working", needsYou: false, line: "" });
    expect(st({ activity: "idle" })).toMatchObject({ icon: "st-idle", tip: "Idle · ready for your next message", line: "" });
    const landed = st({ activity: "idle", pr_merged: true, pr_url: "https://example.test/o/r/pull/42" } as Partial<Instance>);
    expect(landed).toMatchObject({ icon: "st-landed", tip: "Landed · PR #42 merged" });
  });

  it("no state word, no age, no running time on the row itself", () => {
    // The row's markup prints the icon, the name, the flock count, the dots
    // and line 2; the words ride in the icon's tooltip and the row's aria.
    const row = ROW_SRC.slice(ROW_SRC.indexOf('className={"inst-row"'), ROW_SRC.indexOf('<div className="row-l2">'));
    expect(row).toContain("<Icon name={status.icon} size={18} />");
    expect(row).not.toMatch(/fmtAge|fmtDuration|activity_since/);
    expect(row).not.toContain("stagechip");
  });

  it("phrases its tooltip and counts", () => {
    expect(statusTip("Paused", "before Push")).toBe("Paused before Push");
    expect(statusTip("Asks you", "wants to run x")).toBe("Asks you · wants to run x");
    expect(statusTip("Working", "")).toBe("Working");
    expect(failedCount("1 failed")).toBe("1 test failed");
    expect(failedCount("")).toBe("");
  });
});

describe("the row's hover card", () => {
  it("opens after 600 ms, beside the sidebar, never off screen", () => {
    expect(ROW_CARD_DELAY).toBe(600);
    const vp = { width: 1440, height: 900 };
    const card = { width: 300, height: 160 };
    expect(rowCardPlace({ left: 8, right: 252, top: 100 }, 260, card, vp)).toEqual({ left: 268, top: 100 });
    // Near the foot: lifted to fit.
    expect(rowCardPlace({ left: 8, right: 252, top: 860 }, 260, card, vp).top).toBe(900 - 8 - 160);
    // A narrow window (the drawer fills it): over the row instead.
    expect(rowCardPlace({ left: 8, right: 352, top: 100 }, 360, card, { width: 400, height: 900 }).left).toBe(8);
  });

  it("holds the marks the row no longer draws, and the moved label", () => {
    expect(ROW_SRC).toContain('<div className="rc-marks row-marks">');
    expect(ROW_SRC).toContain('{moved?.label && <div className="rc-line">{moved.label}</div>}');
  });
});

describe("line 1's parts", () => {
  it("the status icon opens Needs you at the session's card", () => {
    expect(ROW_SRC).toContain("useUi.getState().openDecisions({ target: title })");
    expect(ROW_SRC).toContain('className={"row-status"');
  });
  it("a moved session shows a 12 px device glyph after its name; its tooltip says why", () => {
    expect(ROW_SRC).toMatch(/className="moved-mark"[\s\S]{0,200}<Icon name="device" size=\{12\}/);
    expect(ROW_SRC).toContain("moved?.label");
  });
  it("the row's tooltip names its agent, and no logo is drawn", () => {
    expect(ROW_SRC).toContain('shown + (agent ? " · " + agent : "")');
    expect(ROW_SRC).not.toContain("<AgentLogo");
  });
  it("the route's dots sit at the right end", () => {
    expect(ROW_SRC).toContain('<ProgressLine size="dots" row={routeRow} className="row-dots" />');
  });
});

describe("the Alt index", () => {
  it("shows 1–9 over the icon column only while Alt is held", () => {
    expect(ROW_CSS).toMatch(/:root\.mf-alt-held \.inst \.idx:not\(:empty\) \{\s*display: inline-flex;/);
    // A picked row is highlighted (tint and a solid accent edge), not a check
    // over the icon and no tick box (./rowPick).
    expect(ROW_CSS).not.toContain(".inst.bulk-picked .idx");
    expect(ROW_CSS).toMatch(/\.inst\.bulk-picked \.inst-row \{\s*background: var\(--sel\);\s*box-shadow: inset 3px 0 0 var\(--accent\);/);
    expect(ROW_CSS).not.toContain("row-pick");
    expect(ROW_CSS).toContain(":root.mf-alt-held .inst-row:has(> .idx:not(:empty)) .row-status {\n  visibility: hidden;");
  });
  it("one document listener toggles the class on <html>", async () => {
    const { watchAltHeld, ALT_HELD_CLASS } = await import("../components/sidebar/SidebarRow");
    const handlers: Record<string, (e: Partial<KeyboardEvent>) => void> = {};
    const classes = new Set<string>();
    const doc = {
      documentElement: { classList: { toggle: (c: string, on: boolean) => (on ? classes.add(c) : classes.delete(c)) } },
      addEventListener: (t: string, h: (e: Partial<KeyboardEvent>) => void) => (handlers[t] = h),
      defaultView: { addEventListener: (t: string, h: (e: Partial<KeyboardEvent>) => void) => (handlers["w" + t] = h) },
    } as unknown as Document;
    watchAltHeld(doc);
    handlers.keydown({ key: "Alt", altKey: true });
    expect(classes.has(ALT_HELD_CLASS)).toBe(true);
    handlers.keyup({ key: "Alt", altKey: false });
    expect(classes.has(ALT_HELD_CLASS)).toBe(false);
    handlers.keydown({ key: "Alt", altKey: true });
    handlers.wblur({});
    expect(classes.has(ALT_HELD_CLASS)).toBe(false);
  });
});

describe("the head's filter", () => {
  const rows = [
    inst({ title: "a", activity: "working", program: "claude" }),
    inst({ title: "b", activity: "clarify", program: "codex" }),
    inst({ title: "c", activity: "offline", program: "claude" }),
    inst({ title: "d", activity: "idle", program: "claude", flight: { id: "f1", total: 3, cursor: 1 } } as never),
  ];
  it("sorts each session into one state", () => {
    expect(rows.map(filterStateOf)).toEqual(["working", "needs", "failing", "resting"]);
  });
  it("lets every session through with nothing ticked; each dimension narrows", () => {
    expect(rows.filter((r) => railFilterPass(r, NO_FILTER)).length).toBe(4);
    expect(filterActive(NO_FILTER)).toBe(false);
    const needs = toggleFilter(NO_FILTER, "state", "needs");
    expect(filterActive(needs)).toBe(true);
    expect(rows.filter((r) => railFilterPass(r, needs)).map((r) => r.title)).toEqual(["b"]);
    const claude = toggleFilter(NO_FILTER, "agent", "claude");
    expect(rows.filter((r) => railFilterPass(r, claude)).map((r) => r.title)).toEqual(["a", "c", "d"]);
    const onRoute = toggleFilter(NO_FILTER, "route", "on");
    expect(rows.filter((r) => railFilterPass(r, onRoute)).map((r) => r.title)).toEqual(["d"]);
    // A second tick of the same choice clears it.
    expect(toggleFilter(needs, "state", "needs")).toEqual(NO_FILTER);
  });
  it("counts what it shows", () => {
    expect(headCount(13, 13)).toBe("13");
    expect(headCount(4, 13)).toBe("4 of 13");
  });
});

describe("the footer", () => {
  const html = (closed: number, fav: number, chip: boolean) =>
    renderToStaticMarkup(
      createElement(
        QueryClientProvider,
        { client: queryClient },
        createElement(SidebarFooter, { closedCount: closed, favCount: fav, setupChip: chip ? createElement("b", null, "Finish setting up") : null }),
      ),
    );
  it("Recently closed · Favorites · Finish setting up · Customize, in that order; Help is the upper bar's (T-143)", () => {
    const h = html(2, 1, true);
    const at = ['id="recent-btn"', 'id="favorites-btn"', "Finish setting up", "Customize"].map((k) => h.indexOf(k));
    expect(at.every((i) => i >= 0), h).toBe(true);
    expect([...at].sort((a, b) => a - b)).toEqual(at);
    expect(h).not.toContain('aria-label="Help"');
  });
  it("draws Recently closed and Favorites only when they hold something", () => {
    const h = html(0, 0, false);
    expect(h).not.toContain("recent-btn");
    expect(h).not.toContain("favorites-btn");
    expect(h).not.toContain("setup-chip-slot");
  });
});

describe("Tools bars start off for a new install (OD-22)", () => {
  it("only Usage and Memory are on out of the box", () => {
    expect(DEFAULT_VISIBLE_BARS).toEqual(["usage", "memory"]);
    for (const k of ["ingestion", "pr-review", "issue-handling", "assistant", "hub", "prompts"]) expect(defaultHiddenBars()).toContain(k);
  });
});
