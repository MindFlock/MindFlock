/** Settings › New work and Routes & checks (T-071, SPEC §8.6, §9.3).
 *
 * Pinned here:
 *  - New work draws Sources (summary rows, Edit in Incoming), Ticket
 *    sessions, Ideas, Sending tasks and Schedule, each row on its registry
 *    id; Routes & checks draws its door, Defaults (in SPEC order) and Verify;
 *  - a save of Ideas' rule lands in the Ideas list's own query (IDEAS_KEY),
 *    so its head line says the new number at once;
 *  - "Always ask before sending" saves through the Router's own call;
 *  - the Sources summary never reads a token;
 *  - a row an environment variable sets shows that value, locked, with
 *    "Set by environment" and the variable's name;
 *  - no card opens more than 6 rows. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { SettingDef, SettingsSchema } from "../lib/settingsSchema";
import { code } from "./sourceText";

vi.mock("../api/client", () => ({ api: vi.fn(() => new Promise(() => {})), ApiError: class extends Error {} }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { NewWork, sourcesWords, watchWords, withIdeaSettings, FAILURE_CHOICES } = await import("../components/settings/screens/NewWork");
const { RoutesChecks } = await import("../components/settings/screens/RoutesChecks");
const { RegistryRow, ENV_CHIP, envHelp } = await import("../components/settings/SectionRows");
const { SCHEMA_KEY } = await import("../components/settings/SettingsNav");
const { SettingsCtx } = await import("../components/settings/useSettings");
const { autoLine } = await import("../components/ideas/ideaWords");
const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");

type FS = { readFileSync(p: string, enc: string): string };
const fs = (await import(/* @vite-ignore */ "node:" + "fs")) as FS;
const DOC = JSON.parse(fs.readFileSync(new URL("../../../docs/schemas/settings.registry.json", import.meta.url).pathname, "utf8"));

/** The committed registry as the route serves it on an empty store. */
function schema(patch: Record<string, Partial<SettingDef>> = {}): SettingsSchema {
  return {
    version: DOC.version,
    groups: DOC.groups,
    sections: DOC.sections,
    settings: DOC.settings.map((d: SettingDef) => ({
      ...d,
      value: d.storage === "localStorage" ? null : d.default,
      changed: d.storage === "localStorage" ? null : false,
      set_by_env: false,
      ...(patch[d.id] || {}),
    })),
    changed: 0,
  };
}

const MODEL = {
  settings: {},
  status: "ready",
  reload: async () => {},
  saveField: async () => true,
  saveGroup: async () => true,
  saveGroups: async () => true,
  get: () => undefined,
};

function render(el: unknown, s: SettingsSchema = schema()): string {
  const client = new QueryClient();
  client.setQueryData(SCHEMA_KEY, s);
  const g = globalThis as Record<string, unknown>;
  g.document ??= { documentElement: { getAttribute: () => null }, getElementById: () => null };
  g.window ??= {};
  return renderToStaticMarkup(
    createElement(
      QueryClientProvider,
      { client },
      createElement(SettingsCtx.Provider, { value: MODEL as never }, createElement(el as never, { gotoScreen: () => {} } as never))
    )
  );
}

const cardTitles = (html: string) => [...html.matchAll(/class="ui-card-title">([^<]*)</g)].map((m) => m[1]);

describe("New work", () => {
  const html = render(NewWork);

  it("draws its five cards in SPEC order", () => {
    expect(cardTitles(html)).toEqual(["Sources", "Ticket sessions", "Ideas", "Sending tasks", "Schedule"]);
  });

  it("every row of the section is on the page under its registry id", () => {
    const ids = DOC.settings.filter((d: SettingDef) => d.section === "new-work" && !d.file_only).map((d: SettingDef) => d.id);
    expect(ids).toEqual(expect.arrayContaining(["ideas.session_limit", "work.send_ask_first", "flights.schedule_usage_skip"]));
    for (const id of ids) expect(html, id).toContain('id="' + id + '"');
  });

  it("Sources sums each source up and opens Incoming", () => {
    expect(html).toMatch(/id="door-incoming"[^>]*data-door="incoming"[^>]*>Edit in Incoming</);
    expect(html).toMatch(/id="ticketing.sources"[\s\S]*?None yet[\s\S]*?data-open-intake="tickets"/);
    expect(html).toMatch(/id="github.enabled"[\s\S]*?On · every repo[\s\S]*?data-open-intake="prs"/);
    expect(html).toMatch(/id="github.issues_enabled"[\s\S]*?Off[\s\S]*?data-open-intake="issues"/);
  });

  it("no card opens more than 6 rows", () => {
    for (const chunk of html.split(/<section (?:id="[^"]*" )?class="ui-card-wrap/).slice(1)) {
      const open = chunk.split('class="ui-card-more"', 1)[0];
      expect((open.match(/class="ui-row[ "]/g) || []).length).toBeLessThanOrEqual(6);
    }
  });

  it("Schedule's failure choice says Needs you or Only in the bell, Needs you by default", () => {
    expect(FAILURE_CHOICES).toEqual([
      { value: "", label: "Needs you" },
      { value: "bell", label: "Only in the bell" },
    ]);
    expect(html).toMatch(/id="flights.schedule_failures"[\s\S]*?Needs you[\s\S]*?Only in the bell/);
    expect(html).toMatch(/id="flights.schedule_usage_skip"[\s\S]*?Default: 80/);
  });
});

describe("Ideas' rule moves the Ideas list's head line", () => {
  it("a save lands in the list's own query, and the head line says it", () => {
    const listing = {
      ideas: [],
      settings: { auto: true, session_limit: 50, weekly_limit: 80, max_running: 1 },
      status_line: "",
      ready: true,
      rule: "",
      running: 0,
      usage: { five_hour: 12, weekly: 30 },
    };
    expect(autoLine(listing)).toContain("under 50%");
    const after = withIdeaSettings(listing, { session_limit: 60 });
    expect(autoLine(after)).toContain("under 60%");
    expect(withIdeaSettings(undefined, { session_limit: 60 })).toBeUndefined();
  });

  it("saves to /api/ideas/settings on the Ideas list's key", () => {
    const nw = code("components/settings/screens/NewWork.tsx");
    expect(nw).toContain('IDEAS_PATH + "/settings", { method: "PUT"');
    expect(nw).toContain("queryKey: IDEAS_KEY");
    expect(nw).toContain("qc.setQueryData<IdeasListing>(IDEAS_KEY, (old) => withIdeaSettings(old, next));");
  });
});

describe("Always ask before sending", () => {
  it("saves through the Router's own call (router.json, as 0.24 kept it)", () => {
    const nw = code("components/settings/screens/NewWork.tsx");
    expect(nw).toContain("await setAskFirst(v === true)");
    // The top box sends what the server's preview shows, and the server
    // holds every guess while it is on (tests/unit/test_ask_first.py).
    expect(code("components/omnibox/TopBox.tsx")).toContain("piecesForEnter(t, hereNow, shown)");
  });
});

describe("Sources' words", () => {
  it("names a source, never reads its token", () => {
    expect(sourcesWords([])).toBe("None yet");
    expect(sourcesWords([{ provider: "linear", api_token: "•••set" }, { provider: "jira", label: "Team board" }])).toBe("Linear, Team board");
    expect(sourcesWords([{ provider: "a" }, { provider: "b" }, { provider: "c" }, { provider: "d" }, { provider: "e" }])).toBe("a, b, c and 2 more");
    expect(watchWords(false, ["x/y"])).toBe("Off");
    expect(watchWords(true, [])).toBe("On · every repo");
    expect(watchWords(true, ["x/y"])).toBe("On · 1 repo");
    expect(watchWords(true, ["x/y", "x/z"])).toBe("On · 2 repos");
  });
});

describe("a value an environment variable sets", () => {
  it("is shown and locked, with the variable named", () => {
    const def = schema({ "engine.max_sessions": { value: 7, set_by_env: true } }).settings.find((d) => d.id === "engine.max_sessions")!;
    const html = render(() => createElement(RegistryRow, { def }));
    expect(html).toContain(ENV_CHIP);
    expect(html).toContain(envHelp(def));
    expect(html).toContain("MINDFLOCK_INGESTION_MAX_SESSIONS");
    expect(html).toMatch(/class="set-row-value"[^>]*>7</);
    expect(html).not.toContain("<input");
  });
});

describe("Routes & checks", () => {
  const html = render(RoutesChecks);

  it("opens on Defaults in SPEC order, with Open Routes as its button, then Verify", () => {
    expect(cardTitles(html)).toEqual(["Defaults", "Verify"]);
    expect(html).toMatch(/id="door-routes"[\s\S]*data-door="routes"[^>]*>Open Routes</);
    const at = (s: string) => html.indexOf(s);
    expect(at('id="repository.default_route"')).toBeGreaterThan(0);
    expect(at('id="repository.default_route"')).toBeLessThan(at('id="repository.ship_ask_first"'));
    expect(at('id="repository.ship_ask_first"')).toBeLessThan(at('data-setting="flights.pr_review_plan"'));
    expect(at('data-setting="flights.pr_review_plan"')).toBeLessThan(at('data-setting="repository.fasttrack_failure_notes"'));
  });

  it("every row of the section lands by its registry id", () => {
    for (const d of DOC.settings.filter((x: SettingDef) => x.section === "routes" && !x.file_only))
      expect(html, d.id).toMatch(new RegExp('(id|data-setting)="' + d.id.replace(/\./g, "\\.") + '"'));
  });

  it("Default route for new sessions starts on Just the agent", () => {
    expect(html).toMatch(/id="repository.default_route"[\s\S]*?Default: Just the agent/);
  });
});
