/** Round 15 triggers (docs/flights.md "Triggers"): `TriggerKind` grows
 * main_push / main_red / hook with their chip words; the Takes off section
 * shows each with its fields — the repository watched (a PathField), quiet
 * minutes, Paused; the hook's address read-only with Copy once the plan is
 * saved (a hint before); the trigger kinds that start their own session.
 * Server-rendered with the settings seeded in a QueryClient; the handlers
 * are pinned in the source. */

import { createElement, type ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { code, css } from "./sourceText";
import type { FlightPlan, FlightTrigger } from "../lib/flights";

vi.mock("../api/client", () => ({ api: vi.fn(() => new Promise(() => {})), ApiError: class extends Error {} }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");
const { TakeoffFields, HookUrlRow } = await import("../components/flights/TakeoffDialog");
const { TRIGGER_LABEL, TRIGGER_GROUPS, TRIGGER_HINT, EVENT_TRIGGERS, EVENT_LABEL, MAIN_TRIGGERS, hookUrl, triggerMakesSession } = await import("../lib/flights");

(globalThis as Record<string, unknown>).document ??= {
  hidden: false,
  addEventListener: () => {},
  removeEventListener: () => {},
  getElementById: () => null,
  querySelector: () => null,
};

const TOKEN = "ab".repeat(16);
const plan = (trigger: FlightTrigger): FlightPlan => ({
  id: "p_t",
  name: "Guard",
  description: "",
  builtin: false,
  trigger,
  session: { repo_path: "", program: "", model: "", in_place: false },
  steps: [{ id: "s1", kind: "agent", title: "Agent", config: {}, on_fail: "halt" }],
  updated: 1,
});

function render(el: ReactElement) {
  const c = new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } });
  c.setQueryData(["settings"], {});
  return renderToStaticMarkup(createElement(QueryClientProvider, { client: c }, el));
}

const esc = (t: string) => t.replace(/'/g, "&#x27;");
const fields = (trigger: FlightTrigger) => render(createElement(TakeoffFields, { plan: plan(trigger), onChange() {} }));

describe("the trigger kinds", () => {
  it("three more, with their chip words", () => {
    expect(TRIGGER_LABEL.main_push).toBe("When main moves");
    expect(TRIGGER_LABEL.main_red).toBe("When main is red");
    expect(TRIGGER_LABEL.hook).toBe("When a hook fires");
    expect(Object.keys(TRIGGER_LABEL)).toEqual(["manual", "ticket", "pr", "issue", "schedule", "main_push", "main_red", "hook"]);
    expect(MAIN_TRIGGERS).toEqual(["main_push", "main_red"]);
  });

  it("the ones that start their own session", () => {
    expect(["manual", "schedule", "main_push", "main_red", "hook"].every((k) => triggerMakesSession(k as never))).toBe(true);
    expect(["ticket", "pr", "issue"].some((k) => triggerMakesSession(k as never))).toBe(false);
  });

  it("the hook address: origin + /api/hooks/flyway/<token>, empty until saved", () => {
    expect(hookUrl({ token: TOKEN }, "https://mf.example")).toBe("https://mf.example/api/hooks/flyway/" + TOKEN);
    expect(hookUrl({ token: "" }, "https://mf.example")).toBe("");
    expect(hookUrl({}, "https://mf.example")).toBe("");
    // No window on the server: a bare path.
    expect(hookUrl({ token: TOKEN })).toBe("/api/hooks/flyway/" + TOKEN);
    const src = code("lib/flights.ts");
    expect(src).toContain('window.location.origin : "")');
  });
});

describe("Takes off: the three triggers' fields", () => {
  it("Starts asks one question first: By hand · On a schedule · When something happens", () => {
    const html = fields({ kind: "manual", schedule: null, paused: false });
    for (const g of TRIGGER_GROUPS) expect(html).toContain(">" + g.label + "</button>");
    // By hand: no second row of kinds, and a line that says nothing starts it.
    expect(html).not.toContain("fl-event-kinds");
    expect(html).toContain(esc(TRIGGER_HINT.manual));
    expect(html).toMatch(/aria-pressed="true"[^>]*>By hand</);
  });

  it("When something happens: only then the six kinds, as chips (TRIGGER_LABEL on their titles)", () => {
    const html = fields({ kind: "issue", schedule: null, paused: false });
    expect(html).toMatch(/aria-pressed="true"[^>]*>When something happens</);
    expect(html).toContain("fl-event-kinds");
    for (const k of EVENT_TRIGGERS) {
      expect(html).toContain(">" + EVENT_LABEL[k as keyof typeof EVENT_LABEL] + "</button>");
      expect(html).toContain('title="' + TRIGGER_LABEL[k] + '"');
    }
    expect(html).toMatch(/role="radio" aria-checked="true"[^>]*title="Issue"/);
    expect(html).toContain(esc(TRIGGER_HINT.issue));
    // An Incoming-work kind has no on/off of its own and starts no session here.
    expect(html).not.toContain("Starts by itself");
    expect(html).not.toContain('id="fl-plan-repo"');
  });

  it("When main moves: the repository watched is a PathField, quiet minutes, Paused — and the session it starts", () => {
    const html = fields({ kind: "main_push", schedule: null, paused: false, repo: "/home/me/repo", quiet_minutes: 60 });
    expect(html).toContain('id="fl-trigger-repo"');
    expect(html).toContain('value="/home/me/repo"');
    expect(html).toContain("Watches");
    expect(html).toContain("a new tip starts it");
    expect(html).toContain('aria-label="Quiet minutes (min)"');
    // The switch says what ON means; on = not paused.
    expect(html).toContain(">Starts by itself</span>");
    expect(html).toMatch(/class="fl-toggle on" aria-pressed="true"/);
    // Its own session: the Repository / Agent / Model fields follow.
    expect(html).toContain('id="fl-plan-repo"');
    expect(html).toContain("Agent");
    // No hook address, no schedule.
    expect(html).not.toContain("fl-hook-url");
    expect(html).not.toContain("Which days");
  });

  it("When main is red says what it watches", () => {
    const html = fields({ kind: "main_red", schedule: null, paused: true, repo: "/r", quiet_minutes: 15 });
    expect(html).toContain("red starts it");
    expect(html).toContain('value="15"');
    // Paused: the switch is OFF, and a line says what that means.
    expect(html).toMatch(/class="fl-toggle" aria-pressed="false"/);
    expect(html).toContain("Paused: nothing is deleted, it just won&#x27;t start until you switch this back on.");
    // A quiet time other than the default opens More options and names it.
    expect(html).toMatch(/<details class="fl-more" open="">/);
  });

  it("When a hook fires: a hint before the plan is saved, the address with Copy after", () => {
    const before = fields({ kind: "hook", schedule: null, paused: false, token: "" });
    expect(before).toContain("Save to get the address");
    expect(before).not.toContain("fl-hook-copy");
    expect(before).toContain('aria-label="Quiet minutes (min)"');
    expect(before).not.toContain('id="fl-trigger-repo"');
    const after = fields({ kind: "hook", schedule: null, paused: false, token: TOKEN, quiet_minutes: 60 });
    expect(after).toContain('aria-label="Hook address"');
    expect(after).toContain('value="/api/hooks/flyway/' + TOKEN + '"');
    expect(after).toContain("readOnly");
    expect(after).toContain(">Copy</button>");
    expect(after).toContain("POST anything here");
  });

  it("the hook row alone", () => {
    const html = render(createElement(HookUrlRow, { plan: plan({ kind: "hook", schedule: null, paused: false, token: TOKEN }) }));
    expect(html).toContain('class="fl-hook-url"');
    expect(html).toContain('class="test-btn fl-hook-copy"');
  });

  it("the handlers: repo, quiet and paused patch the trigger; Copy writes the clipboard and says so", () => {
    const src = code("components/flights/TakeoffDialog.tsx");
    expect(src).toContain("onChange({ trigger: { ...plan.trigger, repo: v } })");
    expect(src).toContain('onChange({ trigger: { ...plan.trigger, quiet_minutes: v === "" ? 0 : v } })');
    expect(src).toContain("onChange={(on) => onChange({ trigger: { ...plan.trigger, paused: !on } })}");
    expect(src).toContain("navigator.clipboard.writeText(url)");
    expect(src).toContain('toast("Copied the hook address")');
    // Electron has no prompt/alert: the address is an input one can select.
    expect(src).toContain("onFocus={(e) => e.currentTarget.select()}");
    expect(src).toContain("const needsSession = triggerMakesSession(kind);");
  });

  it("styles: the address takes the row, Copy beside it", () => {
    const sheet = css("components/flights/TakeoffDialog.css");
    expect(sheet).toMatch(/\.fl-hook-url\s*\{[^}]*display:\s*flex/);
    expect(sheet).toMatch(/\.fl-hook-url \.fl-input\s*\{[^}]*flex:\s*1 1 auto/);
    expect(sheet).toMatch(/\.fl-hook-copy\s*\{[^}]*white-space:\s*nowrap/);
  });
});
