import { describe, expect, it } from "vitest";
import { destinationLine, pickDraft, sentLine, type FeedbackDraft } from "../lib/feedback";
import TOPBAR from "../components/TopBar.tsx?raw";
import HELP from "../components/help/HelpMenu.tsx?raw";
import TOPBAR_CSS from "../components/TopBar.css?raw";
import SIDEBAR from "../components/sidebar/Sidebar.tsx?raw";
import FOOTER from "../components/sidebar/SidebarFooter.tsx?raw";
import SIDEBAR_CSS from "../components/sidebar/Sidebar.css?raw";
import PALETTE from "../components/palette/CommandPalette.tsx?raw";
import LIBFEEDBACK from "../lib/feedback.ts?raw";
import KEYMAP from "../lib/keymap.ts?raw";

const draft = (id: string, created: number): FeedbackDraft => ({
  id,
  title: "t-" + id,
  body: "b",
  kind: "bug",
  session: "",
  created,
  removed: 0,
});

describe("feedback", () => {
  it("says where a report goes and as whom before Send", () => {
    expect(destinationLine({ repo: "MindFlock/MindFlock", signed_in: true, login: "octo" })).toBe(
      "Posted publicly on GitHub (MindFlock/MindFlock) as octo."
    );
    expect(destinationLine({ repo: "MindFlock/MindFlock", signed_in: true, login: "" })).toBe(
      "Posted publicly on GitHub (MindFlock/MindFlock)."
    );
    expect(destinationLine({ repo: "MindFlock/MindFlock", signed_in: false, login: "" })).toContain("pre-filled GitHub page");
    expect(destinationLine(null)).toBe("");
  });

  it("every destination line says the report is public", () => {
    for (const signed_in of [true, false]) {
      expect(destinationLine({ repo: "r", signed_in, login: "" }).toLowerCase()).toContain("public");
    }
  });

  it("says what happened after Send", () => {
    expect(sentLine({ ok: true, via: "github", url: "u", number: 12 })).toBe("Thanks — filed as issue #12.");
    expect(sentLine({ ok: true, via: "browser", url: "u" })).toContain("press Submit there");
  });

  it("opens on the draft asked for, else the newest, else blank", () => {
    const drafts = [draft("new", 2), draft("old", 1)];
    expect(pickDraft(drafts, "old")?.id).toBe("old");
    expect(pickDraft(drafts, "gone")?.id).toBe("new");
    expect(pickDraft(drafts, null)?.id).toBe("new");
    expect(pickDraft([], "x")).toBeNull();
  });
});

/** Where the box is opened from: the upper bar's ? (SPEC §5.7, OD-61), one
 * Help in one place; its Report a problem… is the 1.0 report, and an agent's
 * drafted report keeps a row there while one waits. Never a button beside
 * the version on the top bar, never a ? at the sidebar foot. */
describe("? Help", () => {
  it("the top bar has no Feedback button any more", () => {
    expect(TOPBAR).not.toContain("tb-feedback");
    expect(TOPBAR).not.toContain("openFeedback");
    // The logo opens What's new, its tooltip "What's new in 0.24": the
    // running version's words, as Help says them, never written by hand.
    expect(TOPBAR).toMatch(/<Tooltip label=\{whatsNewTip\}>\s*<button type="button" id="brand-logo-btn" className="tb-brand" onClick=\{openWhatsNew\}>/);
    expect(TOPBAR).toContain("const whatsNewTip = whatsNewLabel(engineVersion(useDoctor().data?.version));");
    expect(TOPBAR).not.toContain("What's new in 1.0\"");
  });
  it("is the upper bar's ?, and the sidebar foot has none", () => {
    expect(TOPBAR).toContain('import { HelpMenu, whatsNewLabel } from "./help/HelpMenu";');
    expect(TOPBAR).toContain("{showHelp && <HelpMenu />}");
    expect(FOOTER).not.toContain("HelpMenu");
    expect(FOOTER).not.toContain('id="help-btn"');
    expect(SIDEBAR + FOOTER).not.toContain('id="shortcuts-btn"');
  });
  it("holds Ask how something works…, Keyboard shortcuts, Docs, What's new and Report a problem…, in that order", () => {
    const at = (label: string) => HELP.indexOf(label);
    // SPEC §12.2 S52: Ask how something works… is the first row.
    expect(at('label: "Ask how something works…"')).toBeGreaterThan(0);
    expect(at('label: "Ask how something works…"')).toBeLessThan(at('label: "Keyboard shortcuts"'));
    expect(at('label: "Keyboard shortcuts"')).toBeLessThan(at('label: "Docs"'));
    expect(at('label: "Docs"')).toBeLessThan(at("label: whatsNewLabel(s.version)"));
    expect(at("label: whatsNewLabel(s.version)")).toBeLessThan(at('label: "Report a problem…"'));
    expect(HELP).toContain('shortcuts: () => useUi.getState().openDialogFor("shortcuts"),');
    expect(HELP).toContain("whatsNew: () => openWhatsNew(),");
    expect(HELP).toContain("report: () => openReportProblem(),");
    expect(HELP).toContain("docs: () => openInBrowser(docsUrl()),");
    // A guest has no report row (the server refuses a guest).
    expect(HELP).toMatch(/if \(!s\.guest\)\s*out\.push\(\s*s\.drafts > 0/);
  });
  it("a drafted report waiting is a calm mark on ? Help, and Report a problem… opens the drafts", () => {
    expect(HELP).toContain("const drafts = useFeedbackDrafts(!guest);");
    expect(HELP).toContain('{drafts > 0 && <span className="tb-dot" aria-hidden="true" />}');
    expect(HELP).toContain("drafts: () => openFeedback(),");
    // SPEC §12.2 S53: "Report a problem…" says "2 drafts from your agents"
    // and opens them, with Send (shellMenus.test walks it).
    expect(HELP).toContain('{ id: "report", label: "Report a problem…", icon: "send", sub: draftsLine(s.drafts), onSelect: a.drafts }');
    expect(TOPBAR_CSS).not.toMatch(/\.tb-dot \{[^}]*var\(--red/);
    // Re-read when an agent drafts one and when the box closes; never polled.
    expect(LIBFEEDBACK).toContain('ev.subscribe("feedback.draft", () => void queryClient.invalidateQueries({ queryKey: FEEDBACK_KEY }))');
    expect(LIBFEEDBACK).toContain("staleTime: Infinity,");
    expect(LIBFEEDBACK).not.toContain("refetchInterval");
  });
  it("behaves like the app's menus: keyboard, Esc, downward from the bar, no window.prompt", () => {
    expect(HELP).toContain("{...m.triggerProps}");
    expect(HELP).toContain("<Menu");
    expect(HELP).toContain('id="help-menu"');
    expect(HELP).toContain('side="bottom"');
    expect(HELP).toContain("width={280}");
    expect(HELP).not.toMatch(/window\.(prompt|confirm|alert)\(/);
    // No bespoke look left in the sidebar's sheet.
    expect(SIDEBAR_CSS).not.toMatch(/#help-(menu|btn)/);
    // A Delete or Ctrl+W pressed in it is about the menu, never the session.
    expect(KEYMAP).toMatch(/POPOVER_IDS = \[[^\]]*"help-menu"/);
  });
  it("the palette entry stays", () => {
    expect(PALETTE).toContain('label: "Send feedback or report a problem…"');
    expect(PALETTE).toContain("run: () => openFeedback(),");
  });
});
