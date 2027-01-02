/**
 * The one dialog frame (SPEC §4.7, T-025): every dialog is a ui/Dialog, its
 * head a title, one line and the × (ui/Dialog DialogTitleRow; the old
 * DialogHead and its "Close" word are gone — dialogsOneFrame.test.ts keeps
 * them out); views as tabs under the title (ui/DialogTabs) for To-do; To-do's
 * one row for every blocking item, its chip words and its head counts
 * (todo/todoWords.ts).
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { DialogTabs, tabKeyTarget } from "../components/ui/DialogTabs";
import { isQuestion, rowAsk, rowChip, rowPurpose } from "../components/todo/todoWords";
import { SURFACE_NOTES } from "../components/settings/screens/Appearance";
import type { NeedsYouRow } from "../lib/needsYou";
import { code, css, CSS, SRC } from "./sourceText";

const row = (kind: NeedsYouRow["kind"], extra: Partial<NeedsYouRow> = {}) =>
  ({ key: extra.title ?? "s", title: "s", kind, rank: 0, ...extra }) as NeedsYouRow;

describe("the views that are pages, not dialogs", () => {
  it("Incoming and Settings draw their own page heads (Needs you is a view with its own head, T-034; Settings is a page, T-060; Incoming is a view, T-053)", () => {
    // Incoming is a view drawn as a page (SPEC §8.4.2): its own title row
    // (IncomingHead), no dialog head, no top edge.
    expect(code("components/intake/IntakeDialog.tsx")).toContain("<IncomingHead");
    expect(code("components/work/IncomingTab.tsx")).not.toContain("top-dialog");
    // Settings is a page now (SPEC §9.1): no top edge.
    expect(code("components/settings/SettingsPage.tsx")).not.toContain("top-dialog");
  });
});

/** Every ui/Dialog of T-025's move, by file: each draws its head through
 * ui/Dialog (a title prop), never an <h2> or a head row of its own. */
const MOVED = [
  "components/PeerSessionViewer.tsx",
  "components/dialogs/AgentSignIn.tsx",
  "components/dialogs/AssistantAgentDialog.tsx",
  "components/dialogs/CommitDialog.tsx",
  "components/dialogs/ConnectGitHub.tsx",
  "components/dialogs/CouldntDoDialog.tsx",
  "components/dialogs/FavoritesDialog.tsx",
  "components/dialogs/GuestNameDialog.tsx",
  "components/dialogs/InstallTerminal.tsx",
  "components/dialogs/MakePrDialog.tsx",
  "components/dialogs/MemoryLowDialog.tsx",
  "components/dialogs/MoveSessionDialog.tsx",
  "components/dialogs/MoveToRepoDialog.tsx",
  "components/dialogs/PromptsDialog.tsx",
  "components/dialogs/RecentDialog.tsx",
  "components/dialogs/RedZonesDialog.tsx",
  "components/dialogs/RenameDialog.tsx",
  "components/dialogs/SetupDialog.tsx",
  "components/dialogs/TodoReminder.tsx",
  "components/feedback/FeedbackDialog.tsx",
  "components/flights/SkyGuide.tsx",
  "components/flights/StopCatalog.tsx",
  "components/flights/StopDialog.tsx",
  "components/omnibox/PastSessionDialog.tsx",
  "components/onboarding/HowItWorks.tsx",
  "components/settings/screens/peer/GuestLinks.tsx",
  "components/settings/screens/peer/InviteSessions.tsx",
  "components/settings/screens/peer/ShareSessions.tsx",
  "components/whatsNew/WhatsNew.tsx",
  "extensions/ExtensionDialog.tsx",
];

describe("every dialog's head (T-025)", () => {
  it("each moved dialog opens a ui/Dialog (or ui/Confirm) and draws no head of its own", () => {
    for (const p of MOVED) {
      const c = code(p);
      expect(c, p).toMatch(/<(Dialog|UiDialog|Confirm)\b/);
      expect(c, p).not.toMatch(/<h2[\s>]/);
      expect(c, p).not.toContain('className="ws-head');
      expect(c, p).not.toMatch(/<div className="(tpl-head|nf-head|todo-head)/);
    }
  });

  it("no file hand-draws a .ws-head row", () => {
    const hand = Object.keys(SRC).filter((p) => p !== "components/Modal.tsx" && /className="ws-head[ "]/.test(code(p)));
    expect(hand).toEqual([]);
  });

  it("New (1.0, T-051) draws ui/Dialog's head: a title, one line, its \"?\", the ×", () => {
    // SPEC §8.4.1: New is a ui/Dialog M. Its head is NewWorkHead (ui/Dialog's
    // classes) on both pages, never a "Close" word nor a hand-made row.
    const c = code("components/dialogs/NewSessionDialog.tsx");
    expect(c).toContain("<NewWorkHead");
    expect(c).not.toMatch(/<h2[\s>]/);
    const head = code("components/work/NewWorkWindow.tsx");
    expect(head).toContain('className="ui-dlg-head nw-head"');
    expect(head).toContain('className="ui-dlg-x" aria-label="Close"');
    expect(head).not.toMatch(/>\s*Close\s*</);
  });

  it("the top-bar dialogs share one top inset, so their titles sit at one height", () => {
    const top = (sheet: string, sel: string) => {
      const body = css(sheet).match(new RegExp(sel.replace(/[#-]/g, "\\$&") + " \\{([^}]*)\\}"))?.[1] ?? "";
      return body.match(/(?:^|;|\s)padding:\s*([\d.]+px)/)?.[1];
    };
    expect(top("components/intake/IntakeDialog.css", "#intake-panel")).toBe("16px");
    expect(top("components/dialogs/NewSessionDialog.css", "#new-form")).toBe("16px");
    expect(top("components/dialogs/NewSessionDialog.css", "#templates-card")).toBe("16px");
  });

  it("Scheduled: no window of its own; Incoming's head with no tour ? (SPEC §10.3), the empty line only for an empty list", () => {
    // The Schedule window retired into Incoming › Scheduled (T-055).
    expect(code("components/dialogs/TemplatesDialog.tsx")).not.toContain("<Modal");
    const sch = code("components/work/ScheduledTab.tsx");
    expect(sch).toContain("<IncomingHead");
    expect(sch).not.toContain("TourButton");
    expect(sch).not.toContain("useAutoTour");
    expect(sch).toContain("{loaded && n === 0 && !loose.length && (");
    // The hint is a sentence, not a lowercase fragment.
    expect(sch).toContain('<span className="scd-head-hint">Run now, or schedule one</span>');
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

  it("Decisions' views are tabs (your list's among them), and the leftovers view has one name", () => {
    const todo = code("components/todo/TodoDialog.tsx");
    // Your list's own tabs (Couldn't do and Left over among them, T-034);
    // Your answers is a page of its own; your list's own history (what was
    // checked off or removed) is a tab of Your list, never under the answers.
    expect(code("components/decisions/DecisionsView.tsx")).toContain("<DialogTabs tabs={yourListTabs}");
    expect(code("components/decisions/DecisionsView.tsx")).toContain('const yourListTabs = listTabs.map((t) => (t.key === "history" ? { ...t, key: LIST_HISTORY_TAB, label: "Done or dismissed" } : t));');
    expect(todo).toContain('export const LEFT_OVER = "Left over";');
    expect(todo).toContain("finished agent sessions you can tidy up");
    for (const id of ["todo-leftovers", "todo-couldnt", "todo-history"]) expect(todo).toContain('id: "' + id + '"');
    // Incoming's kinds are a ui/Segment (SPEC §8.4.2), not a tab strip.
    expect(code("components/intake/IntakeDialog.tsx")).toMatch(/<div className="inc-seg" id="intake-tabs">\s*<Segment/);
    expect(code("components/intake/IntakeDialog.tsx")).not.toContain("<DialogTabs");
  });
});

describe("one To-do row, its words", () => {
  it("the chip says what kind of stop it is, in the shared words and tones", () => {
    expect(rowChip(row("asking"))).toEqual({ label: "Asks you", tone: "attention" });
    expect(rowChip(row("asking", { attn: { p: 0, title: "s", reason: "", question: "Which?" } as never }))).toEqual({
      label: "Asks you",
      tone: "attention",
    });
    expect(rowChip(row("asking"), undefined, { kind: "select" } as never).label).toBe("Asks you");
    expect(rowChip(row("halted"))).toEqual({ label: "Failed", tone: "failed" });
    expect(rowChip(row("wait_for_me", { waiting: { kind: "flight_paused" } as never })).label).toBe("Paused");
    expect(rowChip(row("wait_for_me", { waiting: { kind: "flight_wait" } as never })).label).toBe("Asks you");
    expect(rowChip(row("plan", { plan: 2 })).label).toBe("Asks you");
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

  it("the head says no counts: each is said once, by its tab or its group", () => {
    const dlg = code("components/todo/TodoDialog.tsx");
    expect(dlg).not.toContain("todo-tally");
    expect(dlg).not.toContain("todoHeadCounts");
    expect(code("components/todo/todoWords.ts")).not.toContain("todoHeadCounts");
  });
});

describe("the shared words and count fill (lib/stateWords)", () => {
  it("the Needs you count is the stack's own, the lower bar's number (lib/waiting's count)", () => {
    // Said once, in the stack's head and on the lower bar's tab (T-034).
    expect(code("components/decisions/DecisionsView.tsx")).toContain("const pill = stackPill(tally);");
    // The group under it is headed with the same number (lib/waiting's count).
    expect(code("components/todo/TodoDialog.tsx")).toContain('<span className={"todo-count " + NEED_YOU_COUNT_CLASS}>{list.count}</span>');
    expect(code("lib/waiting.ts")).toContain("count: needsYouCount(");
    expect(code("components/todo/TodoDialog.css")).toContain(".todo-count.mf-count-need-you {");
    expect(code("components/ui/DialogTabs.tsx")).toContain('t.tone === "attention" ? " " + NEED_YOU_COUNT_CLASS');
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
    // One calm place: no footer at all; an empty list is its one sentence,
    // under the line saying what was just done when the last folder went.
    expect(tidy).not.toContain('className="tidy-foot"');
    const empty = tidy.slice(tidy.indexOf(") : !anything ? ("), tidy.indexOf('id="tidy-empty"'));
    // resultBox: the one result line (and Start a session here after a
    // deleted session's folder came back), drawn only when there is one.
    expect(empty).toMatch(/^\) : !anything \? \(\s*<>\s*(?:\{\s*\}\s*)?\{resultBox\}\s*<p className="tidy-empty[^"]*"\s*$/);
    expect(tidy).toMatch(/const resultBox = result \? \(\s*<p className="tidy-reason" role="status" id="tidy-result" aria-live="polite">\s*\{result\}/);
  });

  it("Intake hides + Add source while the add wizard is open", () => {
    expect(code("components/intake/IntakeDialog.tsx")).toContain("const doorOpen = !adding && wizards === 0;");
    expect(code("components/intake/IntakeDialog.tsx")).toContain("{doorOpen ? (");
    expect(code("components/intake/kit.tsx")).toContain("AddFlowOpenCtx");
  });

  it("a disabled primary looks disabled in both themes", () => {
    // Not the panel-2 fill every live secondary button wears (pass 2, M9).
    // ONE disabled look for every tier, in system.css: no fill, a solid edge.
    // Settings' dashed edge leaked into every .btn-primary app-wide and read
    // as a wrong style (2026-12-15): it is gone, not scoped.
    expect(code("styles/system.css")).toMatch(/\.btn:disabled,\s*\.btn-primary:disabled \{[^}]*background: transparent;[^}]*border-style: solid;/);
    expect(Object.keys(CSS).map(css).join("\n")).not.toMatch(/:disabled[^{]*\{[^}]*border-style: dashed/);
  });

  it("each quiet theme says what sets it apart", () => {
    for (const k of ["", "raven", "heron", "owl", "wren", "magpie"]) expect(SURFACE_NOTES[k], k).toBeTruthy();
    expect(new Set(Object.values(SURFACE_NOTES)).size).toBe(Object.keys(SURFACE_NOTES).length);
    expect(code("components/settings/screens/Appearance.tsx")).toContain('<span className="sw-note">');
  });
});
