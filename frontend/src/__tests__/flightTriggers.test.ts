/** Round 15 triggers (docs/flights.md "Triggers"): `TriggerKind` grows
 * main_push / main_red / hook with their chip words; a saved route's Starts
 * row (routes/RouteStarts, where the "When … starts" dialog retired, T-044)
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
const { HookUrlRow } = await import("../components/flights/TakeoffDialog");
const { RouteStarts } = await import("../components/routes/RouteStarts");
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
const fields = (trigger: FlightTrigger) => render(createElement(RouteStarts, { plan: plan(trigger), onChange() {}, initialOpen: true }));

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

describe("Starts: the three triggers' fields", () => {
  it("Starts asks one question first: By hand · On a schedule · When something happens", () => {
    const html = fields({ kind: "manual", schedule: null, paused: false });
    for (const g of TRIGGER_GROUPS) expect(html).toContain(">" + g.label + "</button>");
    // By hand: no second question, and a line that says nothing starts it.
    expect(html).not.toContain("rs-event\"");
    expect(html).toContain("Nothing starts it by itself");
    expect(html).toMatch(/role="radio" aria-checked="true"[^>]*>By hand</);
  });

  it("When something happens: only then the six kinds, in a Picker", () => {
    const html = fields({ kind: "issue", schedule: null, paused: false });
    expect(html).toMatch(/role="radio" aria-checked="true"[^>]*>When something happens</);
    expect(html).toContain('class="ui-picker rs-event"');
    expect(html).toContain('aria-label="' + EVENT_LABEL.issue + ', When this happens"'); // the words on it first
    expect(EVENT_TRIGGERS).toEqual(["ticket", "pr", "issue", "main_push", "main_red", "hook"]);
    expect(html).toContain(esc(TRIGGER_HINT.issue));
    // An Incoming-work kind has no on/off of its own and starts no session here.
    expect(html).not.toContain("Starts by itself");
    expect(html).not.toContain('id="rs-repo-p_t"');
  });

  it("When main moves: the repository watched is a PathField, On — and the session it starts", () => {
    const html = fields({ kind: "main_push", schedule: null, paused: false, repo: "/home/me/repo", quiet_minutes: 60 });
    expect(html).toContain('id="rs-watch-p_t"');
    expect(html).toContain('value="/home/me/repo"');
    expect(html).toContain("Watches");
    expect(html).toContain("a new tip starts it");
    // The switch says what ON means; on = not paused.
    expect(html).toMatch(/role="switch" aria-checked="true"[^>]*aria-label="Starts by itself"/);
    expect(html).toContain('<span class="re-set-value">Starts by itself</span>');
    // Its own session: the Repository / Agent rows follow; quiet waits under More options.
    expect(html).toContain('id="rs-repo-p_t"');
    expect(html).toContain('aria-label="Default, Agent"');
    expect(html).toMatch(/class="re-more-toggle rs-more-toggle" aria-expanded="false"/);
    expect(html).not.toContain('aria-label="Quiet minutes"');
    // No hook address, no schedule.
    expect(html).not.toContain("fl-hook-url");
    expect(html).not.toContain("Which days");
  });

  it("When main is red says what it watches", () => {
    const html = fields({ kind: "main_red", schedule: null, paused: true, repo: "/r", quiet_minutes: 15 });
    expect(html).toContain("red starts it");
    // Paused with no folder for its session: OFF, and it can't go on until one is picked.
    expect(html).toMatch(/role="switch" aria-checked="false" disabled=""/);
    expect(html).toContain("Pick a folder first. Then switch it on.");
    // Paused with a folder: the switch is OFF, and a line says what that means.
    const withFolder = render(
      createElement(RouteStarts, {
        plan: { ...plan({ kind: "main_red", schedule: null, paused: true, repo: "/r", quiet_minutes: 15 }), session: { repo_path: "/r", program: "", model: "", in_place: false } },
        onChange() {},
        initialOpen: true,
      })
    );
    expect(withFolder).toMatch(/role="switch" aria-checked="false"[^>]*aria-label/);
    expect(withFolder).not.toContain('disabled=""');
    expect(withFolder).toContain("Paused: nothing is deleted, it just won&#x27;t start until you switch this back on.");
    // A quiet time other than the default opens More options and names it.
    expect(html).toMatch(/class="re-more-toggle rs-more-toggle" aria-expanded="true"/);
    expect(html).toContain('aria-label="Quiet minutes"');
    expect(html).toContain('value="15"');
  });

  it("When a hook fires: a hint before the plan is saved, the address with Copy after", () => {
    const before = fields({ kind: "hook", schedule: null, paused: false, token: "" });
    expect(before).toContain("Save to get the address");
    expect(before).not.toContain("fl-hook-copy");
    expect(before).not.toContain('id="rs-watch-p_t"');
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
    expect(html).toContain('class="btn btn-secondary fl-hook-copy"');
  });

  it("the handlers: repo, quiet and paused patch the trigger; Copy writes the clipboard and says so", () => {
    const src = code("components/routes/RouteStarts.tsx");
    expect(src).toContain("onChange={(v) => setTrigger({ repo: v }, 600)}");
    expect(src).toContain('setTrigger({ quiet_minutes: v === "" ? 0 : Math.max(0, Math.round(Number(v) || 0)) }, 600)');
    expect(src).toContain("onChange={(v) => setTrigger({ paused: !v })}");
    expect(src).toContain("const sessionRows = triggerMakesSession(kind) && kind !== \"manual\";");
    const door = code("components/flights/TakeoffDialog.tsx");
    expect(door).toContain("navigator.clipboard.writeText(url)");
    expect(door).toContain('toast("Copied the hook address")');
    // Electron has no prompt/alert: the address is an input one can select.
    expect(door).toContain("onFocus={(e) => e.currentTarget.select()}");
  });

  it("styles: the address takes the row, Copy beside it", () => {
    const sheet = css("components/flights/TakeoffDialog.css");
    expect(sheet).toMatch(/\.fl-hook-url\s*\{[^}]*display:\s*flex/);
    expect(sheet).toMatch(/\.fl-hook-url \.fl-input\s*\{[^}]*flex:\s*1 1 auto/);
    expect(sheet).toMatch(/\.fl-hook-copy\s*\{[^}]*white-space:\s*nowrap/);
  });
});
