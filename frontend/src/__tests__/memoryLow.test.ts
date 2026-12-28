/** Settings › Your computers › When this computer runs short (SPEC §13.1,
 * T-110): the ladder's one card, its one-computer form, what each control
 * keeps, and the rows' "↩ Bring back" (Coming back = Ask me). */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})) }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const ML = await import("../components/settings/screens/MemoryLow");
const { SettingsCtx } = await import("../components/settings/useSettings");
const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");
const { offersComeBack } = await import("../lib/comeBack");

const MODEL = { settings: {}, reload: async () => {}, saveField: async () => true, saveGroup: async () => true, saveGroups: async () => true, get: () => undefined };

function render(seed?: (c: InstanceType<typeof QueryClient>) => void): string {
  const client = new QueryClient();
  seed?.(client);
  return renderToStaticMarkup(
    createElement(QueryClientProvider, { client }, createElement(SettingsCtx.Provider, { value: MODEL as never }, createElement(ML.MemoryLow))),
  );
}

const twoComputers = (c: InstanceType<typeof QueryClient>) => {
  c.setQueryData(["placement-devices", "move-to"], {
    peers: [{ device: "mini", ok: true, stale: false, report: { label: "mac-mini", headroom: { memory: { available_mb: 9000 } } } }],
  });
  c.setQueryData(["placement-takes"], { targets: { mini: { takes: true } } });
  c.setQueryData(["placement-settings"], { auto_move: "on" });
  c.setQueryData(["placement-come-back"], { mode: "ask", ok: false, ok_for: 0, moves: [] });
};

describe("When this computer runs short", () => {
  it("is four numbered steps, title and caption as the spec words them", () => {
    const html = render();
    expect(html).toContain(ML.CARD_TITLE);
    expect(html).toContain("Memory or CPU. MindFlock eases it by itself, gentlest first.");
    const badges = [...html.matchAll(/<span class="ladder-badge"[^>]*>(\d)<\/span><span>([^<]+)</g)].map((m) => m[1] + " " + m[2]);
    expect(badges).toEqual(["1 New starts wait", "2 Put idle sessions to sleep", "3 Move sessions to another computer", "4 Pause new turns"]);
    // Never folded into More options.
    expect(html).not.toContain("More options");
  });

  it("with one computer, step 3 reads 'Needs a second computer of yours with MindFlock · Add a computer…' and the rows under it hide", () => {
    const html = render();
    expect(html).toContain(ML.NEEDS_SECOND);
    expect(html).toContain("Add a computer…");
    for (const gone of ["Move them to", "Never moved", "Coming back", "Automatically"]) expect(html, gone).not.toContain(gone);
  });

  it("with another computer: Automatically · Ask me · Never, and Move them to · Never moved · Coming back under it", () => {
    const html = render(twoComputers);
    expect(html).not.toContain(ML.NEEDS_SECOND);
    expect(html).toMatch(/Move them to[\s\S]*mac-mini[\s\S]*Never moved[\s\S]*See which ›[\s\S]*Coming back/);
    expect(html).toMatch(/class="ladder-subs"/);
    expect(html.match(/>Automatically</g)?.length).toBe(2);
    expect(html).toContain("What moved, and why");
  });

  it("step 3 keeps 0.24's auto_move: unset reads Ask me, and the three words write on / ask / off", () => {
    expect(ML.moveMode(undefined)).toBe("ask");
    expect(ML.moveMode("on")).toBe("on");
    expect(ML.moveMode("off")).toBe("off");
    expect(ML.moveMode("weird")).toBe("ask");
    expect(ML.MOVE_MODES.map((m) => [m.label, m.value])).toEqual([
      ["Automatically", "on"],
      ["Ask me", "ask"],
      ["Never", "off"],
    ]);
    expect(code("components/settings/screens/MemoryLow.tsx")).toContain("onChange={(v) => void saveCfg({ auto_move: v })}");
  });

  it("step 2 is both ways idle sessions sleep for memory", () => {
    expect(ML.sleepOn(undefined, undefined)).toBe(true);
    expect(ML.sleepOn(0, undefined)).toBe(false);
    expect(ML.sleepOn(5, { shed_idle: false })).toBe(false);
    expect(ML.sleepPatch(false, 7, { cap: 1 })).toEqual({ memory_sleep_minutes: 0, agent_memory: { cap: 1, shed_idle: false } });
    expect(ML.sleepPatch(true, 0, undefined)).toEqual({ memory_sleep_minutes: 5, agent_memory: { shed_idle: true } });
    expect(ML.sleepPatch(true, 9, undefined).memory_sleep_minutes).toBe(9);
  });

  it("Move them to names the computers that take sessions", () => {
    const c = (name: string, takes: boolean) => ({ key: name, name, takes, connected: true, word: "fine", free: "", alwaysOn: false, report: null });
    expect(ML.takersLine([c("a", false)])).toBe("No other computer takes sessions yet");
    expect(ML.takersLine([c("mac-mini", true)])).toBe("mac-mini");
    expect(ML.takersLine([c("a", true), c("b", true), c("c", true)])).toBe("a, b and 1 more");
  });

  it("sits in the runs-short slot, before the Placement details", () => {
    expect(code("components/settings/screens/Devices.tsx")).toMatch(/data-slot="runs-short">\s*<MemoryLow \/>\s*<DevicesPlacement \/>/);
  });
});

describe("↩ Bring back on a row (Coming back = Ask me)", () => {
  const st = (o: object) => ({ mode: "ask" as const, ok: true, ok_for: 900, moves: [{ id: "m1", title: "api", namespaced: "mini::api", device: "mini" }], ...o });

  it("only in Ask me, once fine for 15 minutes, and only for what the ladder moved", () => {
    expect(offersComeBack(st({}), "mini::api")).toBe(true);
    expect(offersComeBack(st({}), "mini::docs")).toBe(false);
    expect(offersComeBack(st({ ok: false }), "mini::api")).toBe(false);
    expect(offersComeBack(st({ mode: "auto" }), "mini::api")).toBe(false);
    expect(offersComeBack(st({ mode: "never" }), "mini::api")).toBe(false);
    expect(offersComeBack(null, "mini::api")).toBe(false);
  });

  it("is on the row's second line, where no move line is, or one says a Bring back failed", () => {
    const row = code("components/sidebar/SidebarRow.tsx");
    expect(row).toContain("{!editing && offersBringBackAgain(moveLine) && <ComeBackLink inst={inst} />}");
    expect(code("components/grid/DeviceChip.tsx")).toMatch(/<Icon name="undo" size=\{12\} \/> \{BRING_BACK\}/);
  });
});
