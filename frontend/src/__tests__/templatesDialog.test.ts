/** The schedule's saved setups, as Incoming › Scheduled draws them: list,
 * edit inline, delete asked first in the page (never window.confirm, which
 * does nothing in Electron). The reducer and the body builder are pure; the
 * view is props-only and rendered through react-dom/server. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import SRC from "../components/dialogs/TemplatesDialog.tsx?raw";
import TAB from "../components/work/ScheduledTab.tsx?raw";

vi.mock("../api/client", () => ({ api: vi.fn() }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const {
  TEMPLATES_UI_INIT,
  formFromTemplate,
  renameLeaves,
  templateBody,
  templateMeta,
  templatesReducer,
} = await import("../components/dialogs/TemplatesDialog");
const { ScheduledTabView, setupMenu } = await import("../components/work/ScheduledTab");


const T = [
  { name: "fix-tests", program: "claude", prompt: "fix the tests", in_place: false },
  { name: "docs", prompt: "write docs", in_place: true, init_repo: true },
];

function view(over: Partial<Parameters<typeof ScheduledTabView>[0]> = {}) {
  return renderToStaticMarkup(
    createElement(ScheduledTabView, {
      templates: T,
      ui: TEMPLATES_UI_INIT,
      form: formFromTemplate(null),
      busy: false,
      loaded: true,
      onForm: () => {},
      dispatch: () => {},
      onSave: () => {},
      onDelete: () => {},
      ...over,
    })
  );
}

describe("templatesReducer — one thing open at a time", () => {
  it("Delete asks first: the card gets a confirm row, nothing is deleted yet", () => {
    const s = templatesReducer(TEMPLATES_UI_INIT, { t: "ask-delete", name: "docs" });
    expect(s).toEqual({ editing: null, confirming: "docs", error: "" });
  });
  it("Keep (or Escape) withdraws the question", () => {
    const asked = templatesReducer(TEMPLATES_UI_INIT, { t: "ask-delete", name: "docs" });
    expect(templatesReducer(asked, { t: "cancel" })).toEqual(TEMPLATES_UI_INIT);
  });
  it("opening an editor closes the question, and the other way round", () => {
    const asked = templatesReducer(TEMPLATES_UI_INIT, { t: "ask-delete", name: "docs" });
    expect(templatesReducer(asked, { t: "edit", name: "fix-tests" })).toEqual({ editing: "fix-tests", confirming: null, error: "" });
    const editing = templatesReducer(TEMPLATES_UI_INIT, { t: "new" });
    expect(editing.editing).toBe("");
    expect(templatesReducer(editing, { t: "ask-delete", name: "docs" }).editing).toBeNull();
  });
  it("a save or a delete lands back on the plain list; an error stays where it was raised", () => {
    const editing = templatesReducer(TEMPLATES_UI_INIT, { t: "edit", name: "docs" });
    expect(templatesReducer(editing, { t: "error", message: "nope" })).toEqual({ editing: "docs", confirming: null, error: "nope" });
    expect(templatesReducer(editing, { t: "saved" })).toEqual(TEMPLATES_UI_INIT);
    expect(templatesReducer(templatesReducer(TEMPLATES_UI_INIT, { t: "ask-delete", name: "docs" }), { t: "deleted" })).toEqual(TEMPLATES_UI_INIT);
  });
});

describe("templateBody / formFromTemplate — the stored shape both ways", () => {
  it("round-trips a template through the form", () => {
    const f = formFromTemplate({ name: "p", program: "codex", repo_path: "/r", prompt: "x", provisioned: true, workspace_strategy: "clone", init_repo: true });
    expect(f.mode).toBe("provisioned");
    const r = templateBody(f);
    expect("body" in r && r.body).toEqual({ name: "p", program: "codex", repo_path: "/r", prompt: "x", provisioned: true, in_place: false, workspace_strategy: "clone", init_repo: true });
    expect(formFromTemplate({ name: "q", in_place: true }).mode).toBe("in_place");
    expect(formFromTemplate(null).mode).toBe("worktree");
  });
  it("refuses a nameless or over-long name in a sentence, not a server round-trip", () => {
    expect(templateBody(formFromTemplate({ name: "  " }))).toEqual({ error: "A template needs a name." });
    expect("error" in templateBody({ ...formFromTemplate(null), name: "x".repeat(101) })).toBe(true);
  });
  it("a rename deletes the old name; a case change is the server's own overwrite", () => {
    expect(renameLeaves("docs", "Docs v2")).toBe("docs");
    expect(renameLeaves("docs", "DOCS")).toBeNull();
    expect(renameLeaves("", "x")).toBeNull();
  });
  it("sums a template up in one line", () => {
    expect(templateMeta(T[0])).toBe("claude · separate worktree");
    expect(templateMeta(T[1])).toBe("this folder directly · git init");
    // The folder's own name (the card's tooltip has the path), and the New
    // form's words for a provisioned worktree.
    expect(templateMeta({ name: "c", repo_path: "/home/me/r", provisioned: true, workspace_strategy: "clone" })).toBe(
      "r · separate worktree, provisioned (full clone)"
    );
  });
});

describe("Incoming › Scheduled draws the list (ScheduledTabView)", () => {
  it("lists every saved setup with Run now ▾ (Schedule… · Edit… · Delete…), and + Schedule a task", () => {
    const html = view();
    expect(html).toContain('data-name="fix-tests"');
    expect(html).toContain('data-name="docs"');
    expect(html).toContain('id="schedule-task"');
    expect((html.match(/>Run now</g) || []).length).toBe(2);
    expect((html.match(/aria-label="More for “/g) || []).length).toBe(2);
    expect(setupMenu({ onSchedule() {}, onEdit() {}, onDelete() {} }).map((e) => ("label" in e ? e.label : "—"))).toEqual([
      "Schedule…",
      "Edit…",
      "—",
      "Delete…",
    ]);
    expect(html).not.toContain("ui-confirm");
  });
  it("Delete asks first, in a ui/Confirm that names the setup", () => {
    const html = view({ ui: { editing: null, confirming: "docs", error: "" } });
    expect(html).toContain("ui-confirm");
    expect(html).toContain("Delete “docs”?");
    expect(html).toContain(">Keep it<");
    expect(html).toContain(">Delete<");
    expect(html).not.toContain("Delete “fix-tests”?");
  });
  it("edits inline: the row being edited becomes the editor, seeded from it", () => {
    const html = view({ ui: { editing: "docs", confirming: null, error: "" }, form: formFromTemplate(T[1]) });
    expect(html).toContain('class="scd-edit tpl-card tpl-card-editing" data-name="docs"');
    const card = html.slice(html.indexOf('data-name="docs"'));
    expect(card).toContain('value="docs"');
    expect(card).toContain("write docs");
    expect(html).toContain('id="schedule-task"'); // + Schedule a task is still there
  });
  it("+ Schedule a task ▾ › Set one up with every option… opens an empty editor in the list", () => {
    const html = view({ ui: { editing: "", confirming: null, error: "" } });
    expect(html).toContain("tpl-card-new");
    expect(html).toContain('id="tpl-name"');
  });
  it("says so while loading; empty, it says how to put something on a timer", () => {
    expect(view({ templates: [], loaded: false })).toContain("Loading…");
    const empty = view({ templates: [] });
    expect(empty).toContain('id="schedule-empty"');
    expect(empty).toContain("Nothing starts on a timer yet. Schedule a task, or give a saved route a time below.");
    expect(empty).toContain('id="schedule-task"');
  });
  it("shows a failed load at list level instead of loading forever", () => {
    const html = view({ templates: [], loaded: false, loadError: "HTTP 500" });
    expect(html).toContain("Couldn&#x27;t load what&#x27;s on a timer. HTTP 500");
    expect(html).toContain('role="alert"');
    expect(html).not.toContain("Loading…");
    expect(view({ templates: [], loaded: false })).not.toContain("scd-load-error");
  });
  it("never asks through a browser dialog (Electron has none)", () => {
    // the CALL sites, not the docstring that names them as the thing avoided
    expect(SRC).not.toMatch(/window\.(confirm|prompt|alert)\(|[^.\w](confirm|alert|prompt)\(/);
    expect(TAB).not.toMatch(/window\.(confirm|prompt|alert)\(|[^.\w](confirm|alert|prompt)\(/);
  });
});
