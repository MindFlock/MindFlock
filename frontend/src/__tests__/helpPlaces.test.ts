/// <reference types="vite/client" />
/** "Ask how something works": the place registry (lib/helpPlaces) — every
 * target's hook exists in a component, the Settings search is all in it, the
 * words find the right place without a model, and only registry ids from the
 * server become pointers (lib/helpAsk toAnswer) — plus the pop-up's answer
 * text and its entries (? Help's first row, the palette), never for a guest. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";
import HELP_MENU_SRC from "../components/help/HelpMenu.tsx?raw";
import PALETTE_SRC from "../components/palette/CommandPalette.tsx?raw";
import ASK_SRC from "../components/helpAsk/AskHelp.tsx?raw";
import APP_SRC from "../App.tsx?raw";

vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})), ApiError: Error }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const storage = new Map<string, string>();
(globalThis as Record<string, unknown>).localStorage = {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
};

const { HELP_PLACES, placeById, placesForModel, matchPlaces, pointersFor, isWhereQuestion, selectorHooks } = await import(
  "../lib/helpPlaces"
);
const { SETTINGS_SEARCH } = await import("../components/palette/settingsSearch");
const { SETTINGS_PAGE, settingsPath } = await import("../lib/helpPlaces");
import SETTINGS_SRC from "../components/settings/SettingsDialog.tsx?raw";

/** Settings' own list, read from SettingsDialog's SECTIONS: each page's
 * label and its parts (screen → title, "" for an untitled part). */
function settingsSections(): { label: string; parts: [string, string][] }[] {
  const out: { label: string; parts: [string, string][] }[] = [];
  const body = SETTINGS_SRC.slice(SETTINGS_SRC.indexOf("export const SECTIONS"));
  const re = /\{\s*id: "[^"]+",\s*group: "[^"]+",\s*label: "([^"]+)"[\s\S]*?parts: \[([\s\S]*?)\]\s*,?\s*\}/g;
  for (let m = re.exec(body); m; m = re.exec(body)) {
    const parts = [...m[2].matchAll(/screen: "([^"]+)"(?:, title: "([^"]+)")?/g)].map((p) => [p[1], p[2] ?? ""] as [string, string]);
    out.push({ label: m[1], parts });
    if (m[1] === "Experimental") break;
  }
  return out;
}

describe("Help names Settings pages as they are called now (newcomer judge N4)", () => {
  const sections = settingsSections();
  it("knows where every screen sits, as Settings' own list says", () => {
    expect(sections.map((s) => s.label)).toContain("Health");
    const want: Record<string, string> = {};
    for (const s of sections)
      for (const [screen, title] of s.parts) want[screen] = s.parts.length > 1 && title ? s.label + " › " + title : s.label;
    expect(SETTINGS_PAGE).toEqual(want);
  });
  it("every Settings place of Help names a real page, then a real part of it", () => {
    const labels = new Map(sections.map((s) => [s.label, s.parts.map((p) => p[1]).filter(Boolean)]));
    const settingsPlaces = HELP_PLACES.filter((p) => p.reach.kind === "settings" && p.id !== "settings.search");
    expect(settingsPlaces.length).toBeGreaterThan(50);
    for (const p of settingsPlaces) {
      expect(p.label.startsWith("Settings › "), p.label).toBe(true);
      const [, page, part] = p.label.split(" › ");
      expect(labels.has(page), p.label).toBe(true);
      const titled = labels.get(page)!;
      if (titled.length > 1 && part !== undefined) expect([...titled, ...SETTINGS_SEARCH.map((e) => e.label.split(" → ").slice(1).join(" → "))], p.label).toContain(part);
      expect(p.how, p.id).toContain(p.label.slice("Settings › ".length));
    }
  });
  it("the link the newcomer followed says where it lands", () => {
    // Connections has its own page (newcomer judge 5, finding 7).
    expect(placeById("settings.connections.github")!.label).toBe("Settings › Connections › GitHub");
    expect(placeById("settings.doctor")!.label).toBe("Settings › Health › Tools on this computer");
    expect(placeById("settings.workspace")!.label).toBe("Settings › Projects & git › Folders and branches");
  });
  it("an answer's footer names the section, never the file", () => {
    expect(ASK_SRC).toContain('{lead ? "Also in the docs: " : "From the docs: "}');
    expect(ASK_SRC).not.toContain("{answer.source.doc}");
    expect(ASK_SRC).not.toMatch(/answer\.source\.doc\s*\+/);
  });
});
const { selectorParts } = await import("../components/onboarding/CoachTour");
const { toAnswer, takeAskSlot, ASK_GAP_MS, STARTERS } = await import("../components/helpAsk/askApi");
const { AnswerText } = await import("../components/helpAsk/AskHelp");

const SOURCES = import.meta.glob(["../components/**/*.tsx", "../App.tsx"], {
  query: "?raw",
  import: "default",
  eager: true,
}) as Record<string, string>;
const ALL_SRC = Object.values(SOURCES);

type FS = { readFileSync(p: string, enc: string): string };
const fs = (await import(/* @vite-ignore */ "node:" + "fs")) as FS;
const REGISTRY_ROWS = new Set<string>(
  JSON.parse(fs.readFileSync(new URL("../../../docs/schemas/settings.registry.json", import.meta.url).pathname, "utf8"))
    .settings.filter((d: { file_only: boolean }) => !d.file_only)
    .map((d: { id: string }) => d.id),
);

const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** Whether a component renders this hook: an id or class as a string token,
 * an attribute with its value (or the attribute plus the value as a string
 * literal in the same file — a value from a registry, `data-screen={s.key}`). */
function hookExists(h: { kind: "id" | "class" | "attr"; name: string; value?: string }): boolean {
  if (h.kind === "id") {
    // id="x", or a built one: id={"intake-tab-" + t.key} (or, for a tab of
    // DialogTabs, id: "intake-tab-" + t.key) with the rest a literal
    const cut = h.name.split("-");
    const built = cut.slice(1).map((_, i) => [cut.slice(0, i + 1).join("-") + "-", cut.slice(i + 1).join("-")]);
    return ALL_SRC.some(
      (s) =>
        new RegExp(`id=["{]*"${esc(h.name)}"`).test(s) ||
        // a spec's id field (the lower bar's tabs: id: "intake-btn")
        s.includes(`id: "${h.name}"`) ||
        built.some(
          ([pre, rest]) =>
            (s.includes(`id={"${pre}" +`) || s.includes(`id: "${pre}" +`)) && new RegExp(`["']${esc(rest)}["']`).test(s)
        )
    );
  }
  if (h.kind === "class") return ALL_SRC.some((s) => new RegExp(`["'\\s]${esc(h.name)}["'\\s]`).test(s));
  const v = h.value ?? "";
  // A registry row's id is its key, dotted ([id="engine.enabled"]), drawn by
  // RegistryCard from the registry: it exists when the registry places it.
  if (h.name === "id" && v.includes(".")) return REGISTRY_ROWS.has(v);
  return ALL_SRC.some(
    (s) => s.includes(`${h.name}="${v}"`) || (s.includes(`${h.name}=`) && new RegExp(`["']${esc(v)}["']`).test(s))
  );
}

describe("the place registry", () => {
  it("has unique, well-formed ids the server accepts, and says what each place is", () => {
    const ids = HELP_PLACES.map((p) => p.id);
    expect(new Set(ids).size).toBe(ids.length);
    expect(HELP_PLACES.length).toBeGreaterThanOrEqual(50);
    for (const p of HELP_PLACES) {
      expect(p.id, p.id).toMatch(/^[a-z0-9][a-z0-9._:-]*$/);
      expect(p.id.length, p.id).toBeLessThanOrEqual(64);
      expect(p.label.trim(), p.id).not.toBe("");
      expect(p.caption.trim(), p.id).not.toBe("");
      expect(p.caption, p.id).not.toContain("\n");
      expect(p.how.trim(), p.id).not.toBe("");
      expect(p.keywords.length, p.id).toBeGreaterThan(0);
      // the GLOSSARY the tours keep to
      expect(p.caption + " " + p.how, p.id).not.toMatch(/walkthrough|tutorial|orchestrator|\{|`/i);
    }
    for (const m of placesForModel()) expect(m.label.length).toBeLessThanOrEqual(90);
  });

  it("names a target for every place, as a selector list that parses", () => {
    for (const p of HELP_PLACES) {
      expect(p.target, p.id).not.toBe("");
      expect(selectorParts(p.target).length, p.id).toBeGreaterThan(0);
      expect((p.target.match(/"/g) || []).length % 2, p.target).toBe(0);
      expect((p.target.match(/\[/g) || []).length, p.target).toBe((p.target.match(/\]/g) || []).length);
    }
  });

  it("points only at hooks a component really renders — so a renamed id fails here, not in front of someone", () => {
    const missing: string[] = [];
    for (const p of HELP_PLACES)
      for (const h of selectorHooks(p.target)) if (!hookExists(h)) missing.push(`${p.id}: ${h.kind} ${h.name}${h.value ? "=" + h.value : ""}`);
    expect(missing).toEqual([]);
  });

  it("holds every Settings search entry, on its screen, with its words", () => {
    for (const e of SETTINGS_SEARCH) {
      const rest = e.label.split(" → ").slice(1).join(" ");
      const id = "settings." + e.key + (rest ? "." + rest.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "") : "");
      const p = HELP_PLACES.find((x) => x.id === id);
      expect(p?.label, e.label).toBe("Settings › " + settingsPath(e).join(" › "));
      expect(p, e.label).toBeDefined();
      expect(p!.reach).toEqual({ kind: "settings", screen: e.key });
      for (const t of e.terms) expect(p!.keywords, e.label).toContain(t);
      if (e.anchor) expect(p!.target).toBe("#settings-screens " + e.anchor);
    }
  });

  it("points a dialog's place at its own data-tour hook first, today's id after", () => {
    expect(placeById("intake.autostart")!.target).toBe(
      '[data-tour="intake-autostart"], #intake-panel:not(:has([data-tour="intake-autostart"])) #intake-tab-autostart'
    );
    expect(placeById("schedule.new")!.target.split(",")[0]).toBe('[data-tour="schedule-new"]');
    // + New is Home's field with New session (no first page of New any more).
    expect(placeById("new.task")!.target).toBe(".home-input");
    expect(placeById("new.task")!.reach).toEqual({ kind: "new" });
    // every place's own hook comes first: a top-bar fallback never wins over a dialog's control
    for (const p of HELP_PLACES)
      if (p.reach.kind === "dialog") expect(p.target.split(",")[0], p.id).not.toMatch(/-btn$/);
    expect(placeById("topbar.mic")!.target).toBe('[data-tour="voice-mic"], #mic-btn');
  });
});

describe("matching a question to places, without a model", () => {
  const top = (q: string) => matchPlaces(q).map((p) => p.id);
  it.each([
    ["where do I change the theme", "topbar.theme"],
    ["how do I turn on dark mode", "topbar.theme"],
    ["how do I schedule a template", "topbar.schedule"],
    ["where is the bell", "topbar.bell"],
    ["how do I connect GitHub", "settings.connections.github"],
    ["how do I send feedback", "upper.help"],
    ["how do I reopen a closed session", "sidebar.recent"],
    ["where do my worktrees live", "settings.workspace.where-worktrees-live"],
    ["how do I hide the sidebar", "topbar.sidebar"],
    ["where are the ticket sources", "intake.sources"],
    ["how do I start a new session", "topbar.new"],
    ["where are shared files", "hub.panel"],
    ["how many sessions can run at once", "settings.coding.sessions-running-at-once"],
    ["where is the command palette", "topbar.palette"],
  ])("%s → %s", (q, id) => {
    expect(top(q), q).toContain(id);
  });

  it("finds nothing for a question that isn't about the app", () => {
    for (const q of ["how do I bake bread", "what is the capital of France", "write me a poem"]) expect(top(q), q).toEqual([]);
  });

  it("gives at most three", () => {
    for (const q of ["settings", "session", "how do I start"]) expect(matchPlaces(q).length).toBeLessThanOrEqual(3);
  });

  it("knows a where-question", () => {
    for (const q of ["Where is the bell?", "where's Intake", "where do I change the theme", "show me the schedule", "how do I find shared files"])
      expect(isWhereQuestion(q), q).toBe(true);
    for (const q of ["how do I schedule a template", "what does Goes as far as do", "why is my session idle"]) expect(isWhereQuestion(q), q).toBe(false);
  });
});

describe("pointers from the server are registry places, or nothing", () => {
  it("keeps the model's registry ids, in its order, once each", () => {
    expect(pointersFor("x", ["made.up", "topbar.bell", "topbar.bell", "upper.help"]).map((p) => p.id)).toEqual(["topbar.bell", "upper.help"]);
  });

  it("falls back to the words when the model named none of ours", () => {
    expect(pointersFor("where is the bell", ["javascript:alert(1)", 3, null]).map((p) => p.id)).toContain("topbar.bell");
    expect(pointersFor("where is the bell", undefined).map((p) => p.id)).toContain("topbar.bell");
  });

  it("a question about the colours points at the legend and nothing else (judge 9, finding 1)", () => {
    for (const q of ["what do the colours mean", "what does the dot next to a session mean", "what do the icons mean?", "colours"]) {
      expect(pointersFor(q, undefined).map((p) => p.id), q).toEqual(["about.legend"]);
      // a model's unrelated pick (a branch setting, the Spending switch) is not offered
      expect(pointersFor(q, ["settings.spending", "upper.help"]).map((p) => p.id), q).toEqual(["about.legend"]);
    }
    const legend = placeById("about.legend")!;
    expect(legend.reach).toEqual({ kind: "about", page: "terminals" });
    expect(legend.target).toContain("#about-page-card .about-legend");
    // other questions are untouched
    expect(pointersFor("where is the bell", undefined).map((p) => p.id)).not.toContain("about.legend");
  });

  it("an answer the docs don't have offers no places guessed from its words, but a where-question still finds its place (judge 9, finding 1)", () => {
    const q = "how do I make a route run every night?";
    expect(pointersFor(q, undefined).length).toBeGreaterThan(0); // the words alone match something
    expect(toAnswer(q, { text: "The MindFlock docs don't cover that.", found: false }).places).toEqual([]);
    // the model's own pick still shows
    expect(toAnswer(q, { text: "x", found: false, pointers: ["topbar.bell"] }).places.map((p) => p.id)).toEqual(["topbar.bell"]);
    // "where is …": the place is the answer
    expect(toAnswer("where is the bell", { text: "", found: false }).places.map((p) => p.id)).toContain("topbar.bell");
    // an answer the docs have keeps its word matches
    expect(toAnswer(q, { text: "Give it a schedule.", found: true }).places.length).toBeGreaterThan(0);
  });

  it("toAnswer reads only strings and booleans, and resolves pointers through the registry", () => {
    const a = toAnswer("where is the bell", {
      text: "Click the bell.",
      found: true,
      source: { doc: "web-ui.md", heading: "Notifications", path: "Web UI › Notifications", excerpt: 5 },
      model: true,
      pointers: ["topbar.bell", "<img src=x onerror=alert(1)>", { id: "topbar.new" }],
      limited: "yes",
    });
    expect(a.found).toBe(true);
    expect(a.limited).toBe(false);
    expect(a.source).toEqual({ doc: "web-ui.md", heading: "Notifications", path: "Web UI › Notifications", excerpt: "" });
    expect(a.pointers).toEqual(["topbar.bell", "<img src=x onerror=alert(1)>"]);
    expect(a.places.map((p) => p.id)).toEqual(["topbar.bell"]);
    const junk = toAnswer("q", null);
    expect(junk).toMatchObject({ text: "", found: false, source: null, model: false, pointers: [], limited: false });
  });

  it("spaces questions: one asked inside the gap waits out the rest of it, never dropped", () => {
    const t = 10_000_000;
    expect(takeAskSlot(t)).toBe(0);
    expect(takeAskSlot(t + 200)).toBe(ASK_GAP_MS - 200);
    // the next one queues behind that one
    expect(takeAskSlot(t + 300)).toBe(2 * ASK_GAP_MS - 300);
    expect(takeAskSlot(t + 10 * ASK_GAP_MS)).toBe(0);
  });

  it("holding Enter sends nothing more while one is asked, nor the same question again", () => {
    // (only a question asked as the box opens, `fresh`, skips this: the
    // render it runs in still holds the last open's answer)
    expect(ASK_SRC).toMatch(/if \(!text \|\| \(!fresh && phase\.kind === "asking"\)\) return;/);
    expect(ASK_SRC).toContain('!fresh && phase.kind === "answer" && phase.answer.question.toLowerCase() === text.toLowerCase()');
    expect(ASK_SRC).toContain("void askRef.current?.(pending, true);");
  });
});

describe("the pop-up", () => {
  it("draws the answer as text: steps as a list, `code` as code, never HTML", () => {
    const html = renderToStaticMarkup(
      createElement(AnswerText, { text: "Open `Settings`.\n1. Click <b>Appearance</b>\n2) Pick a `Mode`\nDone." })
    );
    expect(html).toContain("<p>Open <code>Settings</code>.</p>");
    expect(html).toContain("<ol><li>Click &lt;b&gt;Appearance&lt;/b&gt;</li><li>Pick a <code>Mode</code></li></ol>");
    expect(html).toContain("<p>Done.</p>");
    expect(html).not.toContain("<b>");
  });

  it("draws a docs passage's marks as text: **bold** bold, links as their words, a lone ** dropped (judge 9, finding 1)", () => {
    const html = renderToStaticMarkup(
      createElement(AnswerText, {
        text:
          "Click **Let your phone reach this computer** there, see [the phone page](javascript:alert).\n" +
          "- **Working:** the agent is in a turn.\n- **Idle:** nothing to do.\n" +
          "Cut inside **bold",
      })
    );
    expect(html).toContain("<p>Click <strong>Let your phone reach this computer</strong> there, see the phone page.</p>");
    expect(html).toContain("<ul><li><strong>Working:</strong> the agent is in a turn.</li><li><strong>Idle:</strong> nothing to do.</li></ul>");
    expect(html).toContain("<p>Cut inside bold</p>");
    expect(html).not.toContain("**");
    expect(html).not.toContain("<a");
    expect(html).not.toContain("javascript");
  });

  it("each open starts with an empty box, and a new question puts the old spotlight away (judge 9, finding 1)", () => {
    const reset = ASK_SRC.slice(ASK_SRC.indexOf("// Each open starts clean"), ASK_SRC.indexOf("}, [open, n]);"));
    expect(reset).toContain('setQ("");');
    expect(reset).toContain('setPhase({ kind: "idle" });');
    expect(reset).toContain("setCoach(null);");
    const ask = ASK_SRC.slice(ASK_SRC.indexOf("const ask = async"), ASK_SRC.indexOf("askRef.current = ask;"));
    expect(ask).toContain("setCoach(null);");
  });

  it("a pointer is a one-step coach mark: no '1 of 1', no dots, no Back — just the card and Done", async () => {
    const { CoachTour } = await import("../components/onboarding/CoachTour");
    const one = renderToStaticMarkup(
      createElement(CoachTour, { steps: [{ target: "", title: "The bell", body: "What needs you." }], onClose: () => {}, skipLabel: "Close" })
    );
    expect(one).not.toContain("1 of 1");
    expect(one).not.toContain(">Back<");
    expect(one).not.toContain("<i ");
    expect(one).toContain(">Done<");
    expect(one).toContain(">Close<");
    const three = renderToStaticMarkup(
      createElement(CoachTour, {
        steps: [1, 2, 3].map((k) => ({ target: "", title: "T" + k, body: "B" })),
        onClose: () => {},
      })
    );
    expect(three).toContain("1 of 3");
    expect(three).toContain(">Back<");
  });

  it("offers a few starter questions", () => {
    expect(STARTERS.length).toBeGreaterThanOrEqual(3);
    expect(STARTERS.length).toBeLessThanOrEqual(5);
    for (const s of STARTERS) expect(s).toMatch(/\?$/);
  });

  it("points with the tours' coach mark and says once what answers", () => {
    expect(ASK_SRC).toContain('import { CoachTour } from "../onboarding/CoachTour"');
    expect(ASK_SRC).toContain("<CoachTour");
    expect(ASK_SRC).toContain("Answers come from MindFlock's own docs");
    expect(ASK_SRC).toContain("Send feedback…");
    // a guest gets nothing
    expect(ASK_SRC).toMatch(/if \(guest\) return null;/);
    expect(APP_SRC).toContain("<AskHelp />");
  });

  it("is a palette command and ? Help's first row (SPEC §12.2 S52), never for a guest", () => {
    expect(HELP_MENU_SRC).toContain('...(s.guest ? [] : [{ id: "ask", label: "Ask how something works…", icon: "help" as const, onSelect: a.ask }]),');
    expect(HELP_MENU_SRC).toContain("ask: () => openAskHelp(),");
    expect(PALETTE_SRC).toMatch(/if \(!config\?\.guest\)\s*acts\.push\(\{\s*label: "Ask how something works…"/);
  });
});

describe("every tip shows this computer's keys (the daily judge's slip: Ctrl+P on a Mac)", () => {
  it("each feature tip, each Help place and each hint line has no Ctrl+, Alt+ or Shift+ on a Mac", async () => {
    const { platformKeys, shownKey } = await import("../lib/platform");
    const { FEATURE_TIPS } = await import("../lib/featureTips");
    const W = await import("../components/dialogs/newSession/startWords");
    const said = [
      ...FEATURE_TIPS.map((t) => t.text),
      ...HELP_PLACES.flatMap((p) => [p.how, p.caption]),
      W.BOX_HINT,
      "Tab destinations · Enter does it · Shift+Enter new line",
    ];
    for (const s of said) expect(platformKeys(s, true), s).not.toMatch(/\b(Ctrl|Alt|Shift)\+/);
    expect(shownKey("Ctrl+P", true)).toBe("⌘P");
    const tipsSrc = code("components/tips/FeatureTips.tsx");
    expect(tipsSrc).toContain("{platformKeys(tip.text, onMac())}");
    expect(tipsSrc).toContain('const chip = tip.keys === "palette" ? topBoxKey(onMac()) : keys.length ? shownKey(keys[0]) : "";');
    expect(tipsSrc).toContain('<kbd className="ftip-key">{chip}</kbd>');
    // The top box's tip says the key the box shows: ⌘K on a Mac, never ⌘P.
    const { topBoxKey } = await import("../lib/platform");
    expect(topBoxKey(true)).toBe("⌘K");
    expect(code("components/work/NewWorkWindow.tsx")).toContain("{platformKeys(BOX_HINT_LINES, onMac())}");
    expect(code("components/work/WorkBox.tsx")).toContain('platformKeys("Tab destinations · Enter does it · Shift+Enter new line", onMac())');
    expect(code("components/omnibox/TopBox.tsx")).toContain('{platformKey("Shift+Enter", onMac())} adds a line.');
    expect(code("components/onboarding/GridEmpty.tsx")).toContain('usableShortcuts("new").map((k) => shownKey(k))');
    const ask = code("components/helpAsk/AskHelp.tsx");
    expect(ask).toContain("platformKeys(answer.places[0].how, onMac())");
    expect(ask).toContain('body: platformKeys(coach.ok ? coach.place.caption : "It isn\'t on screen right now. " + coach.place.how, onMac()),');
  });
});

describe("a key in brackets is a key", () => {
  it("(Ctrl+/) is written ⌘/ on a Mac, the sentence around it kept", async () => {
    const { platformKeys } = await import("../lib/platform");
    expect(platformKeys("Keyboard shortcuts (Ctrl+/) lists every key.", true)).toBe("Keyboard shortcuts (⌘/) lists every key.");
    expect(platformKeys("press Ctrl+B.", true)).toBe("press ⌘B.");
    expect(platformKeys("Keyboard shortcuts (Ctrl+/) lists every key.", false)).toBe("Keyboard shortcuts (Ctrl+/) lists every key.");
  });
});
