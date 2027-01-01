/** UX round 5, the New dialog and the first minutes after Start (judge
 * r5-new): one primary that starts, a folder that is never made implicitly,
 * the non-git question as two radios, the folds, and the menu's honest SHIP
 * items. The dialog is read as text where a behaviour is only visible in its
 * source (vitest runs in node), like newSessionFast.test.ts. */

import { describe, expect, it } from "vitest";
import DIALOG from "../components/dialogs/NewSessionDialog.tsx?raw";
import DESCRIBE from "../components/dialogs/newSession/DescribeSection.tsx?raw";
import FOLDER from "../components/dialogs/newSession/FolderPicker.tsx?raw";
import AGENT from "../components/dialogs/newSession/AgentAccount.tsx?raw";
import WORKSPACE from "../components/dialogs/newSession/WorkspaceFold.tsx?raw";
import FOOTER from "../components/dialogs/newSession/FooterActions.tsx?raw";
import NEW_WINDOW from "../components/work/NewWorkWindow.tsx?raw";
import ROW from "../components/sidebar/SidebarRow.tsx?raw";
import { START_LABEL, advancedSummary, prNeedsGithubReason } from "../components/dialogs/newSession";
import { skipsPermissions } from "../components/dialogs/newSession/LaunchFold";
import { CLOSE_GUARD_MS, closeGuarded } from "../components/sidebar/SidebarRow";
import { FAST_TRACK_LEVELS, NOTHING_TO_PUSH, CONNECT_GITHUB_FOR_PRS, SKIP_PERMS_LABEL, SKIP_PERMS_TITLE } from "../lib/vocab";
import { PR_FALLBACK_HINT, closedToastText, deleteConfirmText } from "../lib/sessionActions";
import { nothingToShip, sessionMenu } from "../lib/sessionMenu";
import { actionCtx } from "../lib/sessionActionTable";
import { TOUR_IDS } from "../lib/tours";
import type { Instance } from "../api/types";

describe("one primary that starts (findings 2, 3; firsthour 3, 18)", () => {
  it("is called Start everywhere in New", () => {
    expect(START_LABEL).toBe("Start");
    expect(FOOTER).not.toContain('"Create"');
    expect(FOOTER.split("{START_LABEL}").length - 1).toBe(2);
  });

  it("names who is asked, and offers ONE recovery when the agent doesn't answer", () => {
    expect(DIALOG).toContain("agentLabel: agentName(canonAgent(program)),");
    expect(DESCRIBE).toContain('id="new-describe-wait"');
    expect(DESCRIBE.split('id="new-describe-fallback"').length - 1).toBe(1);
    // ...and that recovery is the form, never a start in an unseen folder.
    expect(DIALOG).not.toContain("startInstead");
    expect(DIALOG).not.toContain("const startRaw");
  });
});

describe("never create a folder implicitly (finding 1)", () => {
  it("reads a missing folder from the server's check", () => {
    expect(FOLDER).toContain("missing: r.exists === false,");
  });

  it("says No folder at …, blocks Start, and makes it only on Create this folder", () => {
    expect(FOLDER).toContain("No folder at {label}.");
    expect(FOLDER).toContain('id="new-create-folder"');
    expect(DIALOG).toContain('dapi<{ path: string }>("/api/mkdir", { json: { path: parent, name } })');
    // The form's Start is off while it is missing, and submit refuses it too.
    // (Page 1's Start names no folder — it has the agent pick one, for review
    // on the form — so a missing folder does not hold it.)
    expect(FOOTER).not.toContain("(!runMode && !!startBlocked)");
    expect(FOOTER).toContain("describing || !!startBlocked");
    const submit = DIALOG.slice(DIALOG.indexOf("const submit = (over: { prompt?: string; many?: ManyStart } = {}) => {"));
    expect(submit.slice(0, submit.indexOf("\n  };"))).toContain("if (startBlocked) {");
    // Several of New's lines (submitMany) are held by the same check.
    const many = DIALOG.slice(DIALOG.indexOf("const submitMany = async (m: ManyStart): Promise<boolean> => {"));
    expect(many.slice(0, many.indexOf("\n  };"))).toContain("if (startBlocked) {");
    // A plan's proposed folder asks the same question in the same words.
    expect(DIALOG).toContain("const askFolder = newFolderAsk && !newFolderOk ? newFolderAsk : folderMissing ? missingLabel : \"\";");
  });
});

describe("a folder with no git repo asks one question (finding 4; wave 1.20 N5)", () => {
  it("swaps Works in for the plain question: what would happen, then Pick another folder, Make it a project (never for home), Go on anyway", () => {
    expect(WORKSPACE).toContain("export function PlainWorksIn(");
    expect(WORKSPACE).toContain("{top ? HOME_NOT_GIT_LINE : NOT_GIT_LINE}");
    expect(WORKSPACE).toMatch(/\{!top \? \(\s*<Button size="sm" variant="secondary" id="new-plain-make" onClick=\{onMake\}>/);
    expect(WORKSPACE).toContain('<Button size="sm" variant="quiet" id="new-plain-direct" onClick={onDirect}>');
    expect(DIALOG).toContain("plainFolder={plainFolder}");
    expect(DIALOG).toContain("plain={plainAskProps}");
    // Never "below" about a folded control.
    expect(WORKSPACE + DIALOG).not.toMatch(/” below/);
  });
});

describe("density (finding 6 and the can't-use-yet list)", () => {
  it("folds uninstalled agents into the picker's Not installed row, keeping the chosen one", () => {
    expect(AGENT).toMatch(/unusable=\{\s*folded\.length\s*\? \{ label: "Not installed", items: folded\.map/);
    expect(AGENT).toContain("p.name !== program");
    expect(DIALOG).toContain("foldMissing");
  });

  it("the fold holds Name and Save as template; the Route row sits above it (SPEC §7.3); the rest is under Advanced", () => {
    const more = DIALOG.slice(DIALOG.indexOf('id="new-advanced"'), DIALOG.indexOf('id="new-deep"'));
    expect(more).toContain('id="new-title"');
    expect(more).not.toContain('id="new-ft-row"');
    expect(DIALOG.indexOf('id="new-ft-row"')).toBeLessThan(DIALOG.indexOf('id="new-advanced"'));
    expect(more).toContain("<SaveTemplateRow");
    const deep = DIALOG.slice(DIALOG.indexOf('id="new-deep"'));
    for (const id of ['id="new-lane-form-ask"', 'id="new-split-row"', "<GitOptions", "<PlanFirstRow", "<LaunchFold"])
      expect(deep).toContain(id);
    expect(advancedSummary([["a", true], ["b", false], ["c", true]])).toBe("a, c");
  });

  it("greys Open PR / Merge without GitHub, with the menu tooltip's own sentence", () => {
    expect(prNeedsGithubReason(PR_FALLBACK_HINT)).toBe(PR_FALLBACK_HINT.split("\n")[0]);
    expect(prNeedsGithubReason(PR_FALLBACK_HINT)).toContain("MindFlock can’t open or merge the PR for you yet");
    expect(DIALOG).toContain('!prOk && (lane === "pr" || lane === "merge")');
  });

  it("labels the skip-permissions flags with what they do", () => {
    expect(SKIP_PERMS_LABEL).toBe("Skip permission prompts");
    expect(SKIP_PERMS_TITLE).toBe("The agent runs commands and edits files without asking you");
    expect(skipsPermissions("--verbose --dangerously-skip-permissions")).toBe(true);
    expect(skipsPermissions("--verbose")).toBe(false);
  });

  it("one Fast-track label list for every screen", () => {
    expect(FAST_TRACK_LEVELS.map((l) => l.label)).toEqual(["Agent only", "Commit", "Push", "Open PR", "Merge when green"]);
  });
});

describe("after Start (findings 8, 10, 12, 20)", () => {
  const caps = { git: true, tailscale: true, ticketing: true, github: true };
  const ship = (o: Partial<Instance>, c: Record<string, boolean> = caps) => {
    const inst = { title: "s", status: "ready", branch: "me/x", stage: "pr", ...o } as Instance;
    return sessionMenu(inst, actionCtx("s", { inst, caps: c as never })).groups.find((g) => g.id === "ship")!.items;
  };
  const zero = { files: 0, additions: 0, deletions: 0, uncommitted: null };

  it("greys Push / Open PR while there is nothing to ship", () => {
    expect(nothingToShip({ diff_stat: zero } as Instance)).toBe(true);
    expect(nothingToShip({ diff_stat: null } as Instance)).toBe(false);
    const items = ship({ diff_stat: zero });
    const push = items.find((i) => i.key === "push")!;
    expect(push.disabled).toBe(true);
    expect(push.note).toBe(NOTHING_TO_PUSH);
    expect(items.find((i) => i.key === "pr")!.disabled).toBe(true);
  });

  it("greys Open PR without GitHub, and leaves it alone with it", () => {
    const some = { files: 1, additions: 3, deletions: 0, uncommitted: null };
    const off = ship({ diff_stat: some }, { ...caps, github: false });
    expect(off.find((i) => i.key === "pr")!.note).toBe(CONNECT_GITHUB_FOR_PRS);
    expect(off.find((i) => i.key === "push")!.disabled).toBeFalsy();
    expect(ship({ diff_stat: some }).find((i) => i.key === "pr")!.disabled).toBeFalsy();
  });

  it("Close's toast carries its Undo; Delete says what it costs", () => {
    expect(closedToastText("fix-typo")).toBe("Closed “fix-typo”");
    expect(closedToastText("fix-typo", "2 still running")).toBe("Closed “fix-typo” · 2 still running");
    expect(deleteConfirmText({ branch: "me/fix-typo" })).toBe(
      "Ends the session and moves its folder to Left over, uncommitted changes and all; Put back there returns it. Its branch “me/fix-typo” goes too; its commits stay in the repository, and Put back brings the branch back. The session itself can't be brought back: use Close to keep it."
    );
    expect(deleteConfirmText({ in_place: true })).toContain("Its folder and branch stay");
  });

  it("the row ✕ ignores a second click inside the guard", () => {
    expect(CLOSE_GUARD_MS).toBe(400);
    const t = 1_000_000;
    expect(closeGuarded(t)).toBe(false);
    expect(closeGuarded(t + 100)).toBe(true);
    expect(closeGuarded(t + CLOSE_GUARD_MS + 1)).toBe(false);
    expect(ROW).toContain("if (closeGuarded(Date.now())) return;");
  });

  it("the New dialog is a modal dialog, and the two session menus have distinct names", () => {
    // One pane now (no Ticket tab, decision 87): the form is the dialog.
    expect(DIALOG.split('role="dialog"').length - 1).toBe(1);
    expect(DIALOG).toContain('aria-modal="true"');
    expect(ROW).toContain('aria-label={"Session menu for " + shown}');
  });
});

describe("New's hooks (help places point at them; no New tour, SPEC §10.3)", () => {
  it("the task box, Start and Set it up myself keep their data-tour hooks", () => {
    expect(TOUR_IDS).not.toContain("new");
    expect(DESCRIBE).toContain('data-tour="new-task"');
    expect(FOOTER).toContain('data-tour="new-start"');
    expect(FOOTER).toContain('data-tour="new-more"');
    // New's one screen (T-051) carries the same three hooks.
    expect(NEW_WINDOW).toContain('data-tour="new-task"');
    expect(NEW_WINDOW).toContain('data-tour="new-start"');
    expect(NEW_WINDOW).toContain('data-tour="new-more"');
    // Page 1 names no folder any more.
    expect(DESCRIBE).not.toContain('data-tour="new-folder"');
    // and it opens nothing by itself
    expect(DIALOG).not.toContain("useAutoTour");
    expect(DIALOG).not.toContain("TourButton");
  });
});
