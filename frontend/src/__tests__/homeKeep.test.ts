/** Options' panels under + New's cards (components/home/PlanKeep.tsx,
 * keepPlan.ts): Schedule it instead…, Save this setup…, File it as a
 * ticket… — what New's first page kept, now from the cards. Each card's
 * project, agent, computer and route are what is saved; the words stay in
 * the field until a schedule is saved, and stay whatever fails. */

import { describe, expect, it, vi } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

vi.mock("../api/client", () => ({ api: vi.fn() }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const K = await import("../components/home/keepPlan");
const { PlanKeep } = await import("../components/home/PlanKeep");
const { code } = await import("./sourceText");

type PlanItem = import("../components/home/newPlan").PlanItem;

function item(over: Partial<PlanItem> = {}): PlanItem {
  return {
    line: "fix the invoice total rounding",
    repo: { path: "/home/me/code/acme-billing", name: "acme-billing" },
    computer: { name: "laptop", this_computer: true },
    name: "invoice-rounding",
    agent: "codex",
    route: { id: "builtin:lane-pr", label: "Open a PR" },
    fits: [],
    action: "new",
    stops: [],
    ...over,
  };
}
const weekdays = { days: "weekdays" as const, at: "09:00", date: "", weekday: 1 };

describe("what a schedule saves", () => {
  it("one timer a card, its project, agent and route, without the words that said when", () => {
    const out = K.scheduleBodies([item({ line: "every Friday at 9 tidy the export logs" }), item({ line: "bump the lockfile", repo: null, agent: "claude", route: { id: "", label: "Just the agent" } })], weekdays, []);
    expect(out).toHaveLength(2);
    expect(out[0].device).toBe("");
    expect(out[0].body).toMatchObject({ prompt: "Tidy the export logs", repo_path: "/home/me/code/acme-billing", program: "codex", autopilot: "pr", schedule: expect.any(Object) });
    expect(out[1].body).toMatchObject({ prompt: "bump the lockfile", repo_path: "", program: "claude" });
    expect(out[1].body).not.toHaveProperty("autopilot");
  });
  it("two cards with the same words get two names (the server keeps templates by name)", () => {
    const out = K.scheduleBodies([item(), item()], weekdays, []);
    expect(out.map((b) => b.name)).toEqual(["fix the invoice total rounding", "fix the invoice total rounding 2"]);
  });
  it("a card on another computer is saved there, by the key its chip carries", () => {
    const there = item({ computer: { name: "mac-mini", this_computer: false, key: "mac-mini-ts" } as PlanItem["computer"] });
    expect(K.keepDevice(there)).toBe("mac-mini-ts");
    expect(K.keepDevice(item({ computer: { name: "rig", this_computer: false } }))).toBe("rig");
    expect(K.keepDevice(item())).toBe("");
    expect(K.scheduleBodies([there], weekdays, [])[0].device).toBe("mac-mini-ts");
  });
  it("opens on what the words said, else New's default", () => {
    const d = { days: "once" as const, at: "10:00", date: "2026-12-30", weekday: 3 };
    expect(K.scheduleFirst("tidy the logs", d)).toBe(d);
    expect(K.scheduleFirst("every Friday at 9 tidy the logs", d)).toMatchObject({ days: "weekly", at: "09:00" });
  });
});

describe("what a setup saves", () => {
  it("the first card's agent, project and route, the words as its task, under the given name", () => {
    const b = K.setupBody(item(), "  fix the invoice total rounding  ", " Billing fix ", []);
    expect(b.name).toBe("Billing fix");
    expect(b.body).toMatchObject({ name: "Billing fix", prompt: "fix the invoice total rounding", repo_path: "/home/me/code/acme-billing", program: "codex", autopilot: "pr" });
    expect(b.body).not.toHaveProperty("schedule");
  });
});

describe("the panels", () => {
  const draw = (kind: "schedule" | "setup" | "ticket", over: Record<string, unknown> = {}) =>
    renderToStaticMarkup(createElement(PlanKeep, { kind, words: "fix the invoice total rounding", items: [item()], onClose: () => {}, onScheduled: () => {}, bind: () => {}, ...over }));
  it("Schedule it instead…: how often, at, and one primary saying when", () => {
    const html = draw("schedule");
    expect(html).toContain('id="home-schedule"');
    expect(html).toContain("Every weekday");
    expect(html).toMatch(/id="home-schedule-go"[^>]*>Schedule it · /);
    expect(draw("schedule", { items: [item(), item({ line: "two" })] })).toContain("Schedule them · ");
  });
  it("waits for words and for the plan, and says so", () => {
    expect(draw("schedule", { items: null })).toContain("Reading where it runs…");
    expect(draw("schedule", { items: null })).toMatch(/id="home-schedule-go"[^>]*disabled/);
  });
  it("Save this setup…: a name, Save setup", () => {
    const html = draw("setup");
    expect(html).toContain("Save this setup as");
    expect(html).toContain("The agent, the project, the task and the route");
    expect(html).toMatch(/id="home-save-setup-go"[^>]*disabled/);
  });
  it("File it as a ticket…: New's ticket pane with the words as its brief", () => {
    const src = code("components/home/PlanKeep.tsx");
    expect(src).toContain('<NewTicketPane brief={p.words.trim()} onClose={p.onClose} />');
  });
  it("the words stay until a schedule is saved, and whatever fails", () => {
    const src = code("components/home/PlanKeep.tsx");
    // onScheduled (the field clears) only once every timer is saved.
    const go = src.slice(src.indexOf("saveAll(bodies).then("), src.indexOf("return { sched, setSched"));
    expect(go.indexOf("onScheduled();")).toBeGreaterThan(-1);
    expect(go.indexOf("onScheduled();")).toBeLessThan(go.indexOf("(err: unknown) =>"));
    expect(go.slice(go.indexOf("(err: unknown) =>"))).toContain('setError("Couldn\'t schedule it: " + errMsg(err));');
    // A saved setup and a ticket leave the words where they are.
    expect(src.slice(src.indexOf("function SetupPanel"))).not.toContain("onScheduled");
    const start = code("components/home/NewStart.tsx");
    expect(start).toContain("onClose={() => setKeep(null)}");
    expect(start).toMatch(/onScheduled=\{\(\) => \{\s*setKeep\(null\);\s*plan\.reset\(\);\s*onDone\(\);/);
  });
  it("while a panel is open it holds the field's Enter: nothing starts by mistake", () => {
    const start = code("components/home/NewStart.tsx");
    expect(start).toMatch(/useEffect\(\(\) => \{\s*if \(keep\) return;\s*bind\(can \? \(\) => start\(\) : null\);/);
    const src = code("components/home/PlanKeep.tsx");
    expect(src).toMatch(/useEffect\(\(\) => \{\s*bind\(s\.can \? s\.go : null\);/);
    expect(src).toMatch(/useEffect\(\(\) => \{\s*bind\(null\);\s*\}\);/);
    // bind answers what it was given: an arrow without braces would hand it
    // to React as a cleanup, and the page falls over on the next render.
    expect(src).not.toMatch(/useEffect\(\(\) => bind\(/);
    // Start and Options make way for the panel's own primary.
    expect(start).toContain('<div className="home-field-foot" hidden={keep === "schedule" || keep === "setup"}>');
    // display:flex would beat the attribute: the sheet says hidden is hidden.
    expect(code("components/home/home.css")).toMatch(/\.home-field-foot\[hidden\] \{\s*display: none;/);
  });
  it("Undo takes each timer back on the computer it went to", () => {
    const src = code("components/home/PlanKeep.tsx");
    expect(src).toContain("scheduledActions(saved.map((s) => s.name), routedApi(saved), saved.some((s) => !s.device))");
  });
});

describe("+ Schedule a task", () => {
  it("opens Home's field with the schedule panel open", () => {
    expect(code("components/work/ScheduledTab.tsx")).toContain('openHomeNew({ keep: "schedule" });');
    const field = code("components/home/HomeField.tsx");
    expect(field).toContain("if (w.keep) setKeepFirst((k) => ({ kind: w.keep!, n: (k?.n || 0) + 1 }));");
    expect(field).toContain("keepFirst={keepFirst}");
    expect(code("components/home/NewStart.tsx")).toContain("if (keepFirst) setKeep(keepFirst.kind);");
  });
});
