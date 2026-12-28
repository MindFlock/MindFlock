/** Settings › Health (SPEC §9.3, T-067): one status page for connections,
 * tools and this computer.
 *
 * Pinned here:
 *  - the live summary reads "3 connected · 0 need attention", counts a
 *    missing required tool as needing attention and a connection never set up
 *    apart ("· 1 not set up");
 *  - "Install everything missing" sits on the summary when the doctor's plan
 *    has steps, and is gone when nothing is missing;
 *  - What MindFlock talks to, Tools on this computer, This computer and
 *    System logs are ui/Cards; every check and connection is still drawn
 *    (shown or in More options);
 *  - This computer gives general.memory_* their rows and puts "Set by
 *    environment" on a row an environment variable overrides;
 *  - the old deep links (connections, doctor, logs, thiscomputer) still land
 *    on Health, and search finds what moved into a fold. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { ConnectionRow, DoctorPayload } from "../api/types";

const doctorData: { current: DoctorPayload | undefined } = { current: undefined };
vi.mock("../state/queries", async (orig) => ({
  ...(await orig<object>()),
  useDoctor: () => ({ data: doctorData.current, error: null }),
  reprobeDoctor: vi.fn(async () => undefined),
}));
vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})) }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { healthSummary, HealthSummary, Connections, CORE_ROWS, STATE_ICON } = await import("../components/settings/screens/Connections");
const { Doctor, toolsLine, needsLook } = await import("../components/settings/screens/Doctor");
const { ThisComputer, envIds, SET_BY_ENV } = await import("../components/settings/screens/ThisComputer");
const { SystemLogs } = await import("../components/settings/screens/SystemLogs");
const { SECTIONS, resolvePlace, liveSections } = await import("../components/settings/SettingsDialog");
const { SETTINGS_SEARCH, searchSettings } = await import("../components/palette/settingsSearch");
const { SettingsCtx } = await import("../components/settings/useSettings");
const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");
import { code } from "./sourceText";

const row = (over: Partial<ConnectionRow> & Record<string, unknown>): ConnectionRow =>
  ({ id: "x", name: "X", kind: "github", status: "connected", detail: "", action: null, test: null, ...over }) as ConnectionRow;

const MODEL = { settings: {}, reload: async () => {}, saveField: async () => true, saveGroup: async () => true, saveGroups: async () => true, get: () => undefined };

function render(el: unknown, props: Record<string, unknown> = {}): string {
  const g = globalThis as Record<string, unknown>;
  g.document ??= { documentElement: { getAttribute: () => null }, getElementById: () => null, hidden: false };
  g.window ??= {};
  return renderToStaticMarkup(
    createElement(
      QueryClientProvider,
      { client: new QueryClient() },
      createElement(SettingsCtx.Provider, { value: MODEL as never }, createElement(el as never, { gotoScreen: () => {}, onOpenSysLogsPane: () => {}, ...props } as never))
    )
  );
}

const STEPS = [
  { id: "tmux", label: "tmux", cmd: "brew install tmux" },
  { id: "git", label: "git", cmd: "brew install git" },
  { id: "uv", label: "uv", cmd: "brew install uv" },
  { id: "agent-cli", label: "agent CLI (claude)", cmd: "npm i -g x" },
] as unknown as NonNullable<NonNullable<DoctorPayload["install"]>["steps"]>;

describe("Health's live summary", () => {
  const three = [row({ id: "agent", kind: "agent", default: true }), row({ id: "github" }), row({ id: "tk", kind: "tracker" })];

  it("reads '3 connected · 0 need attention' when all is well", () => {
    expect(healthSummary(three, [{ id: "git", status: "ok" }]).text).toBe("3 connected · 0 need attention");
  });

  it("a missing required tool needs attention; an optional one or a warning does not", () => {
    const checks = [
      { id: "tmux", status: "fail" },
      { id: "tailscale", status: "fail", required: false },
      { id: "gh", status: "warn" },
    ];
    expect(healthSummary(three, checks).text).toBe("3 connected · 1 needs attention");
    expect(healthSummary([...three, row({ id: "b", status: "needs_attention" })], checks).text).toBe("3 connected · 2 need attention");
  });

  it("a missing agent CLI counts once, on its agent row, not again as a tool", () => {
    const agent = row({ id: "agent", kind: "agent", status: "needs_attention" });
    const checks = [
      { id: "agent-cli", status: "fail" },
      { id: "agent-auth", status: "fail" },
      { id: "uv", status: "fail" },
    ];
    expect(healthSummary([agent], checks).text).toBe("0 connected · 2 need attention");
  });

  it("a connection never set up is counted apart, never as a problem", () => {
    const s = healthSummary([three[0], row({ id: "tk", kind: "tracker", status: "off" })]);
    expect(s.text).toBe("1 connected · 0 need attention · 1 not set up");
    expect(s.need).toBe(0);
  });

  it("offers Install everything missing on the summary when the doctor's plan has steps", () => {
    doctorData.current = { ok: false, checks: [{ id: "tmux", status: "fail" }], install: { steps: STEPS } };
    const html = render(HealthSummary, { core: three });
    expect(html).toContain('id="settings-connections-summary">3 connected · 1 needs attention<');
    expect(html).toContain('id="doctor-install-btn"');
    expect(html).toContain("Install everything missing");
  });

  it("no button when nothing is missing; the line says so with a green status icon", () => {
    doctorData.current = { ok: true, checks: [{ id: "git", status: "ok" }], install: { steps: [] } };
    const html = render(HealthSummary, { core: three });
    expect(html).toContain(">3 connected · 0 need attention<");
    expect(html).not.toContain("doctor-install");
    expect(html).toContain("conn-ico-connected");
  });

  it("says Checking… before the connections answer", () => {
    expect(render(HealthSummary, { core: null })).toContain(">Checking…<");
  });
});

describe("What MindFlock talks to", () => {
  it("is a ui/Card with the tracker door on its head, and colour only in the status icon", () => {
    doctorData.current = undefined;
    const html = render(Connections);
    expect(html).toContain('id="health-connections"');
    // Named Connections, as the links to it (judge 2 N9), its plain line under it.
    expect(html).toContain('class="ui-card-title">Connections<');
    expect(html).toContain('class="ui-card-sub">What MindFlock talks to: your agents, trackers and services.<');
    expect(html).toMatch(/id="connections-incoming-door"[^>]*>Connect a tracker ›</);
    expect(STATE_ICON).toEqual({ connected: "st-landed", needs_attention: "st-asks" });
    const css = code("components/settings/screens/connections.css");
    expect(css).toMatch(/\.health-conns \.conn-state \.conn-pill \{[^}]*color: var\(--muted\);/);
    expect(css).toMatch(/\.conn-ico-connected \{\s*color: var\(--done\);/);
    expect(css).toMatch(/\.conn-ico-needs_attention \{\s*color: var\(--attn\);/);
  });

  it("shows at most 6 rows; the rest (other agents, more connections) are in its More options fold", () => {
    expect(CORE_ROWS).toBe(6);
    const c = code("components/settings/screens/Connections.tsx");
    expect(c).toContain("const shownCore = core.slice(0, CORE_ROWS);");
    expect(c).toContain("const foldCount = foldedCore.length + otherHere.length + rest.length;");
    for (const part of ["{foldedCore.map(renderRow)}", "{otherHere.map(renderRow)}", "{more.map(renderGroup)}"]) expect(c).toContain(part);
  });
});

describe("Tools on this computer", () => {
  const checks = [
    { id: "git", label: "git", status: "ok" },
    { id: "tmux", label: "tmux", status: "fail", fix: "brew install tmux" },
    { id: "gh", label: "gh", status: "warn", required: false },
    { id: "uv", label: "uv", status: "ok" },
  ];

  it("its first row says what is missing, by name, with Re-check", () => {
    expect(toolsLine(checks)).toBe("1 of 3 missing: tmux");
    expect(toolsLine(checks.filter((c) => c.status !== "fail"))).toBe("All 2 found · 1 to look at");
    expect(toolsLine([{ id: "git", status: "ok" }])).toBe("All 1 found");
  });

  it("draws every check once: problems as rows, the rest in More options", () => {
    doctorData.current = { ok: false, checks, install: { steps: [] } };
    const html = render(Doctor);
    expect(html).toContain('class="ui-card-title">Tools on this computer<');
    expect(html).toMatch(/id="settings-doctor-recheck"[^>]*>Re-check</);
    expect(html).toContain("1 of 3 missing: tmux");
    const open = html.split('class="ui-card-more"')[0];
    const fold = html.split('class="ui-card-more"')[1] || "";
    expect((open.match(/class="doctor-check /g) || []).length).toBe(checks.filter(needsLook).length);
    expect((fold.match(/class="doctor-check /g) || []).length).toBe(checks.filter((c) => !needsLook(c)).length);
    expect(fold).toContain("plus gh, which is optional");
    // The fix and its Copy stay on a missing tool's row.
    expect(open).toContain("brew install tmux");
  });

  it("says the checks didn't run rather than showing nothing", () => {
    doctorData.current = undefined;
    expect(render(Doctor)).toContain("Checking what&#x27;s installed…");
  });
});

describe("This computer", () => {
  it("gives general.memory_* their rows, in More options", () => {
    const html = render(ThisComputer);
    const fold = html.split('class="ui-card-more"')[1] || "";
    for (const f of ["memory_low_pct", "memory_critical_pct", "memory_sleep_minutes"]) expect(fold, f).toContain('data-field="' + f + '"');
    expect(html.split('class="ui-card-more"')[0]).toContain('data-field="max_live_agents"');
  });

  it("puts Set by environment on a row an environment variable overrides", () => {
    expect([...envIds([{ id: "general.keep_awake", set_by_env: true }, { id: "general.fair_share", set_by_env: false }])]).toEqual(["general.keep_awake"]);
    expect(SET_BY_ENV).toBe("Set by environment");
    const t = code("components/settings/screens/ThisComputer.tsx");
    expect(t).toContain('const envChip: EnvChip = (id) => (env.has(id) ? [SET_BY_ENV] : undefined);');
    expect(t).toContain('chips={envChip("general.max_live_agents")}');
  });
});

describe("System logs", () => {
  it("is a card with which log, follow it, the buttons and the log", () => {
    const html = render(SystemLogs);
    expect(html).toContain('class="ui-card-title">The log<');
    for (const id of ["logs-source", "logs-follow", "logs-refresh", "logs-copy", "logs-view"]) expect(html, id).toContain('id="' + id + '"');
  });
});

describe("old links and search still find everything", () => {
  it("doctor, logs and thiscomputer land on Health; connections on its own page (newcomer judge 5, finding 7)", () => {
    const secs = liveSections(false);
    for (const [key, sub] of [
      ["doctor", ""],
      ["logs", "logs"],
      ["thiscomputer", "thiscomputer"],
      ["health/doctor", ""],
    ])
      expect(resolvePlace(key, secs), key).toEqual({ kind: "section", section: "health", sub });
    for (const key of ["connections", "health/connections"])
      expect(resolvePlace(key, secs), key).toEqual({ kind: "section", section: "connections", sub: "" });
    expect(SECTIONS.find((s) => s.id === "health")?.parts.map((p) => p.screen)).toEqual(["doctor", "thiscomputer", "logs"]);
    expect(SECTIONS.find((s) => s.id === "connections")).toMatchObject({ group: "work", label: "Connections", parts: [{ screen: "connections" }] });
  });

  it("search finds the install button, folded connections, memory thresholds and the first-start report", () => {
    const top = (q: string) => searchSettings(q, 3).map((e) => e.label);
    expect(top("install missing")).toContain("Connections → Install everything missing");
    expect(top("mcp")).toContain("Connections → More connections");
    expect(top("other agents")).toContain("Connections → Other agents on this computer");
    expect(top("connect github").some((l) => l.startsWith("Connections"))).toBe(true);
    expect(top("memory threshold")).toContain("Health → Memory thresholds");
    expect(top("first start")).toContain("Health → First-start report");
    expect(top("doctor")).toContain("Doctor");
    expect(top("logs")).toContain("System logs");
    for (const e of SETTINGS_SEARCH.filter((x) => x.label.startsWith("Health →"))) expect(resolvePlace(e.key, liveSections(false))?.kind).toBe("section");
  });
});
