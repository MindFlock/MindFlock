/** One kind of menu (SPEC §4.7, the button sweep's goal 0): every drop-down
 * in the browser UI is a ui/Picker and every menu a ui/Menu, so they look,
 * move and close the same way (Esc, Tab, a press outside; focus back on the
 * trigger). The sweep (docs/qa/1.0-ux-sweep.md) found these drawn by the
 * browser or by their own code:
 *
 *   native <select>   Settings fields with a list (Its voice and the rest),
 *                     the Settings section list at phone width, Recently
 *                     closed › Sort, More › Prompts › Paste into,
 *                     Settings › Projects & git › Editor
 *   own menus         the mic's options, a team run's ⋯ in the sidebar, the
 *                     Shared files paperclip
 *
 * The phone page (/m) is hand-written for phones and keeps native selects on
 * purpose: it is not in src/ and not checked here. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { code, codeFilesWith, src } from "./sourceText";

vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})), apiRaw: vi.fn(async () => ({})) }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { SettingField, SettingsCtx } = await import("../components/settings/useSettings");
const { SortPicker } = await import("../components/dialogs/SortPicker");

const MODEL = {
  settings: { voice: { assistant_voice: "am_puck" } },
  status: "",
  reload: () => {},
  saveField: async () => true,
  saveGroup: async () => true,
  saveGroups: async () => true,
  get: (g: string, f: string) => (g === "voice" && f === "assistant_voice" ? "am_puck" : undefined),
};

describe("drop-downs are ui/Picker", () => {
  it("a Settings field with a list (Its voice) is a Picker showing the value, keeping its group and field", () => {
    const html = renderToStaticMarkup(
      createElement(
        SettingsCtx.Provider,
        { value: MODEL as never },
        createElement(SettingField, {
          group: "voice",
          field: "assistant_voice",
          options: [
            { value: "af_heart", label: "Heart" },
            { value: "am_puck", label: "Puck" },
          ],
        }),
      ),
    );
    expect(html).not.toContain("<select");
    expect(html).toMatch(/<span[^>]*data-group="voice" data-field="assistant_voice"[^>]*><button type="button" class="ui-picker"/);
    expect(html).toContain('class="ui-picker-value">Puck</span>');
  });

  it("Recently closed › Sort is a Picker beside its direction button", () => {
    const html = renderToStaticMarkup(
      createElement(SortPicker, {
        id: "recent-sort",
        options: [
          { key: "closed", label: "Closed", defaultDir: "desc", asc: "oldest first", desc: "newest first" },
          { key: "name", label: "Name", defaultDir: "asc", asc: "A to Z", desc: "Z to A" },
        ],
        pref: { key: "name", dir: "asc" },
        onKey: () => {},
        onFlip: () => {},
      }),
    );
    expect(html).not.toContain("<select");
    expect(html).toMatch(/<button id="recent-sort" type="button" class="ui-picker"/);
    expect(html).toContain('class="ui-picker-value">Name</span>');
    expect(html).toContain('aria-label="Sort direction: A to Z"');
  });

  it.each([
    "components/settings/useSettings.tsx",
    "components/settings/SettingsNav.tsx",
    "components/settings/screens/Ide.tsx",
    "components/dialogs/PromptsDialog.tsx",
    "components/dialogs/SortPicker.tsx",
  ])("%s draws no native select", (path) => {
    expect(code(path)).not.toMatch(/<select\b/);
    expect(code(path)).toMatch(/<Picker\b/);
  });
});

describe("menus are ui/Menu", () => {
  it.each([
    ["components/TopBarMic.tsx", "the mic's options"],
    ["components/sidebar/RunGroupHeader.tsx", "a team run's ⋯"],
    ["components/hub/HubAttach.tsx", "the Shared files paperclip"],
  ])("%s (%s) opens a ui/Menu, not a menu of its own", (path) => {
    const src = code(path);
    expect(src).toMatch(/<Menu\b/);
    expect(src).not.toMatch(/role="menu"/);
    expect(src).not.toMatch(/role="menuitem/);
  });
});

/** The native selects the button sweep left (48 in 27 files) moved to
 * ui/Picker. A native select stays only with its reason written here and
 * beside it in the code; the phone page (/m) is not in src/. */
const NATIVE_SELECT_KEPT: Record<string, string> = {};

describe("no native select is left in the browser UI", () => {
  it("every drop-down in src/ is a ui/Picker (or kept here with its reason)", () => {
    const left = codeFilesWith("<select").filter((p) => /<select\b/.test(code(p)) && !(p in NATIVE_SELECT_KEPT));
    expect(left).toEqual([]);
  });
  it.each(Object.entries(NATIVE_SELECT_KEPT))("%s says why it keeps a native select", (path, why) => {
    expect(why.length).toBeGreaterThan(20);
    expect(src(path)).toMatch(/native select kept:/i);
  });
});

describe("a Picker carries what a native select said", () => {
  it("its tooltip and an invalid value (the error under it is the words)", async () => {
    const { Picker } = await import("../components/ui/Picker");
    const html = renderToStaticMarkup(
      createElement(Picker, { label: "Project", value: "a", onChange: () => {}, items: [{ id: "a", label: "acme" }], title: "Which project", invalid: true })
    );
    expect(html).toContain('title="Which project"');
    expect(html).toContain('aria-invalid="true"');
    const ok = renderToStaticMarkup(createElement(Picker, { label: "Project", value: "a", onChange: () => {}, items: [{ id: "a", label: "acme" }] }));
    expect(ok).not.toContain("aria-invalid");
    expect(code("components/intake/TicketsTab.tsx")).toMatch(/className=\{"tk-choice" \+ \(error \? " field-missing" : ""\)\}\s*invalid=\{!!error\}/);
  });
  it("a row's own tooltip, as an <option title> had: a saved prompt's text, an invite mode's hint", () => {
    const picker = code("components/ui/Picker.tsx");
    // Both kinds of row (a usable one and one under Not installed) carry it.
    expect(picker.match(/title: e\.item\.title,/g)?.length).toBe(2);
    expect(code("components/dialogs/newSession/PromptFold.tsx")).toMatch(/label: p\.name, detail: "Built-in", title: p\.prompt/);
    expect(code("components/dialogs/newSession/PromptFold.tsx")).toMatch(/label: p\.name, detail: "Saved", title: p\.prompt/);
    expect(code("components/settings/screens/peer/InviteSessions.tsx")).toMatch(/label: c\.label,\s*title: c\.hint,/);
  });
});

describe("every list of agents shows their logos", () => {
  it("no agent picker builds plain rows of its own", () => {
    const files = codeFilesWith('searchPlaceholder="Find an agent…"').filter((f) => !/formKit/.test(f));
    expect(files.length).toBeGreaterThan(6);
    for (const f of files) expect(code(f), f).toMatch(/agentPickerItem\(|agentItems\(/);
  });
  it("the search row draws no ring of its own over the shared one", () => {
    expect(src("components/ui/form.css")).toMatch(/\.ui-picker-search input:focus-visible \{\s*outline: none !important;/);
  });
});

describe("nothing hangs over an edge", () => {
  it("a dialog's buttons wrap; a list whose rows carry a sentence opens at full width", () => {
    expect(src("components/ui/dialog.css")).toMatch(/\.ui-dlg-foot \{[^}]*flex-wrap: wrap/);
    expect(code("components/ui/Picker.tsx")).toContain("props.items.some((it) => it.sub) ? 340 :");
  });
});
