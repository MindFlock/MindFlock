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
import { isQuestion, rowAsk, rowChip, rowPurpose } from "../components/todo/todoWords";
import { SURFACE_NOTES } from "../components/settings/screens/Appearance";
import type { NeedsYouRow } from "../lib/needsYou";
import { code, css, CSS, SRC } from "./sourceText";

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

  it("every dialog of the pass uses it: Shared files (Needs you is a view with its own head, T-034; Settings is a page, T-060; New has ui/Dialog's head, T-051; Incoming is a view, T-053)", () => {
    for (const f of ["components/hub/HubPanel.tsx"]) expect(code(f), f).toContain("<DialogHead");
    // Incoming is a view drawn as a page (SPEC §8.4.2): its own title row
    // (IncomingHead), no dialog head, no top edge.
    expect(code("components/intake/IntakeDialog.tsx")).not.toContain("<DialogHead");
    expect(code("components/intake/IntakeDialog.tsx")).toContain("<IncomingHead");
    expect(code("components/work/IncomingTab.tsx")).not.toContain("top-dialog");
    // The drawer closes with the word, like the dialogs.
    expect(code("components/hub/HubPanel.tsx")).toContain('closeId="hub-close"');
    // Settings is a page now (SPEC §9.1): no dialog head, no top edge.
    expect(code("components/settings/SettingsPage.tsx")).not.toContain("<DialogHead");
    expect(code("components/settings/SettingsPage.tsx")).not.toContain("top-dialog");
  });
});

// Every file that opens a <Modal>, sorted by what its top row is (pass 2,
// M9: "the dialogs still have no single frame"). A new dialog fails the
// first test until it is put in one of these lists — and FRAMED is the
// default answer.
/** A title row with Close: DialogHead, nothing hand-made. */
const FRAMED = [
  "components/customize/CustomizeDialog.tsx",
  "components/dialogs/MoveToRepoDialog.tsx",
  "components/dialogs/AgentSignIn.tsx",
  "components/dialogs/AssistantAgentDialog.tsx",
  "components/dialogs/ConnectGitHub.tsx",
  "components/dialogs/FavoritesDialog.tsx",
  "components/ideas/IdeasDialog.tsx",
  "components/dialogs/InstallTerminal.tsx",
  "components/dialogs/PromptsDialog.tsx",
  "components/dialogs/RecentDialog.tsx",
  "components/dialogs/RedZonesDialog.tsx",
  "components/dialogs/SetupDialog.tsx",
  "components/dialogs/TemplatesDialog.tsx",
  "components/hub/HubPanel.tsx",
];
/** A question or a short form: a title, the fields, and its buttons
 * (Cancel among them) at the foot — no head row, no Close. */
const FORM = [
  "components/MemoryConfirm.tsx",
  "components/dialogs/AskDialog.tsx",
  "components/dialogs/CommitDialog.tsx",
  "components/dialogs/CouldntDoDialog.tsx",
  "components/dialogs/GuestNameDialog.tsx",
  "components/dialogs/MakePrDialog.tsx",
  "components/dialogs/MoveDeviceDialog.tsx",
  "components/dialogs/MoveSessionDialog.tsx",
  "components/dialogs/RenameDialog.tsx",
  "components/dialogs/TodoReminder.tsx",
  "components/flights/StopDialog.tsx",
  "components/settings/screens/peer/GuestLinks.tsx",
  "components/settings/screens/peer/InviteSessions.tsx",
  "components/settings/screens/peer/ShareSessions.tsx",
];
/** Not a dialog card: a tour, a picture, the palette, a full-size viewer,
 * a page (Settings). */
const OWN_LOOK = [
  "components/PeerSessionViewer.tsx",
  "components/feedback/FeedbackDialog.tsx",
  "components/flights/SkyGuide.tsx",
  "components/flights/StopCatalog.tsx",
  "components/onboarding/HowItWorks.tsx",
  "components/onboarding/WelcomeTour.tsx",
  "components/palette/CommandPalette.tsx",
  "components/omnibox/PastSessionDialog.tsx",
  "components/settings/SettingsPage.tsx",
  "components/whatsNew/WhatsNew.tsx",
  "components/work/IncomingTab.tsx",
];
/** Still its own head, outside pass 2's dialogs worker's files: the
 * integrator moves it to DialogHead. Shrinks, never grows. */
const NOT_YET = ["extensions/ExtensionDialog.tsx"];

describe("every dialog's head (pass 2, M9)", () => {
  const modals = Object.keys(SRC)
    .filter((p) => p !== "components/Modal.tsx" && /<Modal\b/.test(code(p)))
    .sort();

  it("every file that opens a <Modal> is in exactly one list", () => {
    const listed = [...FRAMED, ...FORM, ...OWN_LOOK, ...NOT_YET];
    expect(new Set(listed).size).toBe(listed.length);
    for (const p of modals) expect(listed, p).toContain(p);
    // NewSessionDialog draws its head inside a host's <Modal>.
    for (const p of listed) expect(SRC[p], p).toBeDefined();
  });

  it("New (1.0, T-051) draws ui/Dialog's head: a title, one line, its \"?\", the ×", () => {
    // SPEC §8.4.1: New is a ui/Dialog M. Its head is NewWorkHead (ui/Dialog's
    // classes) on both pages, never DialogHead's "Close" word nor a hand-made row.
    const c = code("components/dialogs/NewSessionDialog.tsx");
    expect(c).toContain("<NewWorkHead");
    expect(c).not.toContain("<DialogHead");
    expect(c).not.toMatch(/<h2[\s>]/);
    const head = code("components/work/NewWorkWindow.tsx");
    expect(head).toContain('className="ui-dlg-head nw-head"');
    expect(head).toContain('className="ui-dlg-x" aria-label="Close"');
    expect(head).not.toMatch(/>\s*Close\s*</);
  });

  it("a framed dialog draws DialogHead and no head of its own", () => {
    for (const p of FRAMED) {
      const c = code(p);
      expect(c, p).toContain("<DialogHead");
      expect(c, p).not.toMatch(/<h2[\s>]/);
      expect(c, p).not.toContain('className="ws-head"');
      expect(c, p).not.toMatch(/<div className="(tpl-head|nf-head|todo-head)/);
    }
  });

  it("no file but NOT_YET hand-draws a .ws-head row", () => {
    const hand = Object.keys(SRC).filter((p) => p !== "components/Modal.tsx" && /className="ws-head[ "]/.test(code(p)));
    expect(hand.sort()).toEqual([...NOT_YET].sort());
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

  it("Schedule: ? after the title, + New template in the primary slot, the hero only for an empty list", () => {
    const sch = code("components/dialogs/TemplatesDialog.tsx");
    expect(sch).toMatch(/<DialogHead\s+title=\{p\.embedded \? null : "Schedule"\}/);
    expect(sch).toContain('help={<TourButton tour="schedule" />}');
    expect(sch).toContain("templates.length === 0 && planList.length === 0");
    expect(code("components/intake/IntakeDialog.css")).toContain(".ws-head > #templates-new {");
    // The hint is a sentence, not a lowercase fragment.
    expect(sch).toContain('<span className="sch-section-hint">Run now, or add a schedule</span>');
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
    // History is the page Your answers, not a tab of it.
    expect(code("components/decisions/DecisionsView.tsx")).toContain("<DialogTabs tabs={yourListTabs}");
    expect(code("components/decisions/DecisionsView.tsx")).toContain('const yourListTabs = listTabs.filter((t) => t.key !== "history");');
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
    expect(rowChip(row("asking"))).toEqual({ label: "Asks permission", tone: "attention" });
    expect(rowChip(row("asking", { attn: { p: 0, title: "s", reason: "", question: "Which?" } as never }))).toEqual({
      label: "Question",
      tone: "attention",
    });
    expect(rowChip(row("asking"), undefined, { kind: "select" } as never).label).toBe("Question");
    expect(rowChip(row("halted"))).toEqual({ label: "Step failed", tone: "failed" });
    expect(rowChip(row("wait_for_me", { waiting: { kind: "flight_paused" } as never })).label).toBe("Paused");
    expect(rowChip(row("wait_for_me", { waiting: { kind: "flight_wait" } as never })).label).toBe("Your turn");
    expect(rowChip(row("plan", { plan: 2 })).label).toBe("Your turn");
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
