/**
 * The one dialog frame (pass-1 M10–M12, m2–m5, m13): a title row of title,
 * "?", spacer, primary action, Close (Modal.tsx DialogHead); views as tabs
 * under the title (DialogTabs) for To-do and Intake; To-do's one row for every
 * blocking item, its chip words and its head counts (todo/todoWords.ts).
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { DialogHead, DialogTabs, tabKeyTarget } from "../components/Modal";
import { HelpTip } from "../components/InfoTip";
import { isQuestion, rowAsk, rowChip, rowPurpose, todoHeadCounts } from "../components/todo/todoWords";
import { SURFACE_NOTES } from "../components/settings/screens/Appearance";
import type { NeedsYouRow } from "../lib/needsYou";
import { code } from "./sourceText";

const row = (kind: NeedsYouRow["kind"], extra: Partial<NeedsYouRow> = {}) =>
  ({ key: extra.title ?? "s", title: "s", kind, rank: 0, ...extra }) as NeedsYouRow;

describe("the dialog title row", () => {
  it("reads title, ?, spacer, primary action, Close — in that order", () => {
    const html = renderToStaticMarkup(
      createElement(DialogHead, {
        title: "To-do",
        titleId: "t-title",
        help: createElement(HelpTip, { id: "t-help", children: "What waits on you." }),
        actions: createElement("button", { id: "t-act" }, "Pin as pane"),
        onClose: () => {},
        closeId: "t-close",
      })
    );
    const order = ['<h2 id="t-title">To-do</h2>', 'id="t-help"', 'class="dlg-head-sp"', 'id="t-act"', 'id="t-close"'].map((s) =>
      html.indexOf(s)
    );
    for (const at of order) expect(at).toBeGreaterThan(-1);
    expect([...order].sort((a, b) => a - b)).toEqual(order);
    expect(html).toContain('class="ws-head dlg-head');
    expect(html).toContain(">Close</button>");
    // The help is a "?" button, not the ⓘ glyph.
    expect(html).toContain("infotip-help");
  });

  it("an embedded dialog (no title, no Close) draws neither", () => {
    const html = renderToStaticMarkup(createElement(DialogHead, { title: null }));
    expect(html).not.toContain("<h2");
    expect(html).not.toContain("Close");
  });

  it("every dialog of the pass uses it: To-do, Intake, Settings, New, Shared files", () => {
    for (const f of [
      "components/todo/TodoDialog.tsx",
      "components/intake/IntakeDialog.tsx",
      "components/settings/SettingsDialog.tsx",
      "components/dialogs/NewSessionDialog.tsx",
      "components/hub/HubPanel.tsx",
    ])
      expect(code(f), f).toContain("<DialogHead");
    // The drawer closes with the word, like the dialogs.
    expect(code("components/hub/HubPanel.tsx")).toContain('closeId="hub-close"');
    // Settings sits at the same top edge as the others.
    expect(code("components/settings/SettingsDialog.tsx")).toContain('className="top-dialog"');
  });
});

describe("tabs under the title", () => {
  it("draws a tablist; the picked tab is the one tab stop; counts wear their tone", () => {
    const html = renderToStaticMarkup(
      createElement(DialogTabs, {
        id: "x-tabs",
        idPrefix: "x",
        label: "X",
        value: "b",
        onChange: () => {},
        tabs: [
          { key: "a", label: "To-do", count: 3, tone: "attention" },
          { key: "b", label: "Left over", id: "x-left" },
          { key: "c", label: "History", disabled: true },
        ],
      })
    );
    expect(html).toContain('role="tablist"');
    expect(html.match(/role="tab"/g)?.length).toBe(3);
    expect(html).toMatch(/id="x-left"[^>]*aria-selected="true"[^>]*tabindex="0"/);
    expect(html).toMatch(/id="x-tab-a"[^>]*aria-selected="false"[^>]*tabindex="-1"/);
    expect(html).toContain('class="dlg-tab-count tone-attention mf-count-need-you">3<');
    expect(html).toMatch(/<button[^>]*disabled=""[^>]*id="x-tab-c"|id="x-tab-c"[^>]*disabled=""/);
  });

  it("arrows wrap, Home and End jump, other keys do nothing", () => {
    expect(tabKeyTarget("ArrowRight", 2, 3)).toBe(0);
    expect(tabKeyTarget("ArrowLeft", 0, 3)).toBe(2);
    expect(tabKeyTarget("Home", 2, 3)).toBe(0);
    expect(tabKeyTarget("End", 0, 3)).toBe(2);
    expect(tabKeyTarget("Enter", 0, 3)).toBe(-1);
    expect(tabKeyTarget("ArrowRight", 0, 0)).toBe(-1);
  });

  it("To-do's views are tabs, and the leftovers view has one name", () => {
    const todo = code("components/todo/TodoDialog.tsx");
    expect(todo).toContain('<DialogTabs');
    expect(todo).toContain('export const LEFT_OVER = "Left over";');
    expect(todo).toContain("finished agent sessions you can tidy up");
    for (const id of ["todo-leftovers", "todo-couldnt", "todo-history"]) expect(todo).toContain('id: "' + id + '"');
    // Intake's tablist is the same component.
    expect(code("components/intake/IntakeDialog.tsx")).toMatch(/<DialogTabs\s+id="intake-tabs"/);
  });
});

describe("one To-do row, its words", () => {
  it("the chip says what kind of stop it is, in the shared words and tones", () => {
    expect(rowChip(row("asking"))).toEqual({ label: "Permission", tone: "attention" });
    expect(rowChip(row("asking", { attn: { p: 0, title: "s", reason: "", question: "Which?" } as never }))).toEqual({
      label: "Question",
      tone: "attention",
    });
    expect(rowChip(row("asking"), undefined, { kind: "select" } as never).label).toBe("Question");
    expect(rowChip(row("halted"))).toEqual({ label: "Halted", tone: "failed" });
    expect(rowChip(row("wait_for_me", { waiting: { kind: "flight_paused" } as never })).label).toBe("Paused");
    expect(rowChip(row("wait_for_me", { waiting: { kind: "flight_wait" } as never })).label).toBe("Your step");
    expect(rowChip(row("plan", { plan: 2 })).label).toBe("Your step");
  });

  it("a permission prompt shows its command and question, not an empty box", () => {
    const dialog = { command: "uv add redis", question: "Do you want to proceed?" };
    expect(rowAsk(row("asking"), undefined, dialog as never)).toEqual({ code: "uv add redis", text: "Do you want to proceed?" });
    // Not read yet (or unreadable): the session's own ask signal says it.
    expect(rowAsk(row("asking"), { asking: { kind: "permission", text: "Bash: uv add redis" } } as never, null).text).toBe(
      "Bash: uv add redis"
    );
    expect(isQuestion(row("asking"), { asking: { kind: "permission" } } as never, { kind: "permission" } as never)).toBe(false);
  });

  it("the purpose is the subtitle, never a status", () => {
    expect(rowPurpose(row("asking"), { purpose: "Billing export", task_headline: "x" } as never)).toBe("Billing export");
    expect(rowPurpose(row("asking"), { task_headline: "Fix login" } as never)).toBe("Fix login");
    expect(rowPurpose(row("halted", { flight: { plan_name: "Ship it" } as never }))).toBe("Ship it");
  });

  it("the head counts: need-you is the Blocking rows, in the attention tone; zeros left out", () => {
    expect(todoHeadCounts({ blocked: 6, toCheck: 1, open: 2 })).toEqual([
      { key: "need", text: "6 need you", tone: "attention" },
      { key: "check", text: "1 to check" },
      { key: "open", text: "2 on your list" },
    ]);
    expect(todoHeadCounts({ blocked: 1, toCheck: 0, open: 0 })).toEqual([{ key: "need", text: "1 needs you", tone: "attention" }]);
    expect(todoHeadCounts({ blocked: 0, toCheck: 0, open: 0 })).toEqual([]);
  });
});

describe("the shared words and count fill (lib/stateWords)", () => {
  it("To-do's Blocking badge wears the need-you fill and counts with needsYouCount", () => {
    const dlg = code("components/todo/TodoDialog.tsx");
    expect(dlg).toContain('<span className={"todo-count " + NEED_YOU_COUNT_CLASS}>{needsYouCount(rows)}</span>');
    expect(code("components/todo/TodoDialog.css")).toContain(".todo-count.mf-count-need-you {");
    expect(code("components/Modal.tsx")).toContain('t.tone === "attention" ? " " + NEED_YOU_COUNT_CLASS');
  });

  it("Answer has no ellipsis: the pop-up answers, it opens no further choice", () => {
    for (const f of ["components/todo/TodoRow.tsx", "components/todo/BlockingDetail.tsx"]) {
      expect(code(f), f).toContain("{ACTION_WORDS.answer}");
      expect(code(f), f).not.toContain("Answer…");
    }
  });
});

describe("the small fixes", () => {
  it("an empty Left over drops its footer and the window shrinks", () => {
    const tidy = code("components/tidy/TidyView.tsx");
    expect(tidy).toMatch(/\{items\.length > 0 && \(\s*<div className="tidy-foot">/);
    expect(code("components/todo/TodoDialog.css")).toContain('#todo-card[data-view="leftovers"]:has(#tidy-empty)');
  });

  it("Intake hides + Add source while the add wizard is open", () => {
    expect(code("components/intake/IntakeDialog.tsx")).toContain("!adding && wizards === 0 ?");
    expect(code("components/intake/kit.tsx")).toContain("AddFlowOpenCtx");
  });

  it("a disabled primary looks disabled in both themes", () => {
    expect(code("components/settings/screens/screens.css")).toMatch(/\.btn-primary:disabled \{[^}]*background: var\(--panel-2\)/);
  });

  it("each quiet theme says what sets it apart", () => {
    for (const k of ["", "raven", "heron", "owl", "wren", "magpie"]) expect(SURFACE_NOTES[k], k).toBeTruthy();
    expect(new Set(Object.values(SURFACE_NOTES)).size).toBe(Object.keys(SURFACE_NOTES).length);
    expect(code("components/settings/screens/Appearance.tsx")).toContain('<span className="sw-note">');
  });
});
