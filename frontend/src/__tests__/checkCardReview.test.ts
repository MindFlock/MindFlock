/** The check card is the whole review (T-177, SPEC §6.1.1).
 *
 * The one button says in words exactly how far it carries the work, and
 * those words come from the server (backend core.carry), the code that then
 * does it; the press sends them back, so the server does that much or
 * nothing. A failed check gives "Do it anyway: …", amber, no key, and Enter
 * goes to No. D opens the first file's diff in the card. The chip changes
 * this card only; the project's rule is set in Settings. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";
import type { ReviewCard } from "../components/todo/review/types";
import { code, squash } from "./sourceText";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});
const apiMock = vi.fn(async (..._a: unknown[]) => ({}) as unknown);
vi.mock("../api/client", () => ({ api: (...a: unknown[]) => apiMock(...a), instApi: vi.fn(async () => ({})), ApiError: class extends Error {} }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { decisionCards } = await import("../lib/decisions");
const { cardFace, shiftYes } = await import("../lib/cardFace");
const { CAREFUL_LINE, OUTWARD_LINE, serverKeysFor } = await import("../lib/outwardKeys");
const { DecisionCard, cardKeyAct, isAnyway, uncheckedLine } = await import("../components/decisions/DecisionCard");
const { FarChip, farMenu, farWords, ruleDoorLabel } = await import("../components/decisions/FarChip");
const { ReviewBlock } = await import("../components/decisions/ReviewBlock");
const { checksHead, fileDiff, overlapCardKey } = await import("../components/decisions/ReviewBlock");
const { ruleMenu, ruleValue } = await import("../components/settings/project/LooksGoodCard");
const { postVerdict } = await import("../components/todo/review/data");

const NOW = Math.floor(Date.now() / 1000);
const OPTIONS = [
  { id: "", label: "mark it reviewed" },
  { id: "commit", label: "commit" },
  { id: "push", label: "commit, push" },
  { id: "pr", label: "commit, push, open PR" },
  { id: "merge", label: "commit, push, open PR, merge when green" },
];

const inst = (title: string) =>
  ({ title, program: "claude", provider: "claude", status: "running", started: true, stage: "agent", activity: "idle", activity_since: NOW - 60, diff_stat: null, workspace_missing: false, last_turn: null }) as unknown as Instance;
const reviewRow = (fail = false): ReviewCard =>
  ({
    id: "r1",
    session: "csv-export",
    title: "Invoices can now be downloaded as a CSV file",
    branch: "feat/csv",
    base: "main",
    ahead: 1,
    diff: { files: 2, added: 48, removed: 3 },
    pr: null,
    finished_at: NOW - 60,
    claims: [
      { text: "Export writes every invoice", evidence: { result: "pass" } },
      { text: "Amounts keep two decimals", evidence: { result: fail ? "fail" : "pass" } },
    ],
    steps: [],
    verdict: { state: "open" },
    check: null,
  }) as unknown as ReviewCard;
const webCard = (fail = false) => decisionCards({ instances: [inst("csv-export")], reviews: [reviewRow(fail)] }).find((c) => c.kind === "ready_to_check")!;

/** The server's card for it (GET /api/decisions), as core.carry words it. */
const served = (over: { far?: string; failed?: boolean; source?: string; half?: boolean; rule?: string } = {}) => {
  const far = over.far ?? "pr";
  const words = OPTIONS.find((o) => o.id === far)!.label;
  const failed = !!over.failed;
  const outward = ["push", "pr", "merge"].includes(far);
  const label = over.half ? "Do the rest: open PR" : failed && far ? "Do it anyway: " + words : "Looks good: " + words;
  return {
    id: "check:r1@" + (NOW - 60),
    kind: "review",
    glyph: "",
    band: "to_check",
    session: { title: "csv-export" },
    subject: "",
    since: NOW - 60,
    headline: over.half ? "Committed and pushed. Not done: open the PR (gh failed)." : "Invoices can now be downloaded as a CSV file",
    short: "",
    ref: "session:csv-export",
    yes: { label, effect: "Pushes feat/csv and opens a PR into main", op: "yes", outward, careful: failed && !!far },
    no: over.half ? { label: "Leave it here", effect: "What is done stays done; nothing more is sent", op: "no" } : { label: "Send back…", effect: "", op: "no" },
    review: {
      files: [
        { path: "src/export.ts", added: 40, removed: 2 },
        { path: "src/money.ts", added: 8, removed: 1 },
      ],
      diff: { files: 2, added: 48, removed: 3 },
      checks: [
        { name: "Export writes every invoice", detail: "", passed: true },
        { name: "Amounts keep two decimals", detail: failed ? "2 of 40 rows lost a cent" : "", passed: !failed },
      ],
      checks_head: failed ? "1 of 2 failed" : "all 2 passed",
      overlap: null,
      far,
      far_rule: over.rule ?? "set for acme-api",
      far_source: over.source ?? "project",
      far_options: over.half ? [] : OPTIONS,
      project: "acme/acme-api",
      project_name: "acme-api",
      half: over.half ? { done: ["commit", "push"], rest: ["pr"], reason: "gh failed" } : null,
    },
  };
};
const faceOf = (fail: boolean, s: ReturnType<typeof served>) => {
  const c = webCard(fail);
  return { c, f: cardFace(c, "plain", serverKeysFor(c, [s as never])) };
};
const Y = { key: "y" };
const SHIFT_Y = { key: "Y", shiftKey: true };

describe("the one button says the server's words, and its press sends them back", () => {
  it("all checks passed, rule 'commit, push, open PR': the words, ⇧Y, and the press carries far and words", () => {
    const { c, f } = faceOf(false, served());
    expect(f.yes).toMatchObject({ label: "Looks good: commit, push, open PR", effect: "Pushes feat/csv and opens a PR into main", key: "", outward: true, careful: false });
    expect(f.yes!.run).toEqual({
      do: "op",
      op: { op: "verdict", verdict: "looks_good", far: "pr", words: { label: "Looks good: commit, push, open PR", effect: "Pushes feat/csv and opens a PR into main" } },
    });
    // Plain Y never presses it; Shift+Y does (SPEC §6.3, OD-99).
    expect(cardKeyAct(Y, c, f)).toEqual({ act: "say", line: OUTWARD_LINE });
    expect(shiftYes(f)).toBe(f.yes);
    expect(cardKeyAct(SHIFT_Y, c, f)).toEqual({ act: "press", button: f.yes });
  });
  it("a failed check: 'Do it anyway: …', no key at all, not the filled one", () => {
    const { c, f } = faceOf(true, served({ failed: true }));
    expect(f.yes).toMatchObject({ label: "Do it anyway: commit, push, open PR", key: "", careful: true });
    expect(isAnyway(f.yes)).toBe(true);
    expect(cardKeyAct(Y, c, f)).toEqual({ act: "say", line: CAREFUL_LINE });
    expect(cardKeyAct(SHIFT_Y, c, f)).toEqual({ act: "say", line: CAREFUL_LINE });
    const h = renderToStaticMarkup(createElement(DecisionCard, { card: c, face: f, onPress: () => {} }));
    expect(h).toMatch(/class="[^"]*dc-yes-anyway[^"]*"/);
    expect(h).not.toMatch(/class="btn btn-primary[^"]*dc-yes/);
    // The failed check is listed, with the head.
    expect(h).toContain("1 of 2 failed");
    expect(h).toContain("2 of 40 rows lost a cent");
  });
  it("Enter on the stack goes to No on a 'Do it anyway' card (never presses it)", () => {
    const view = squash(code("components/decisions/DecisionsView.tsx"));
    expect(view).toContain('return run({ cmd: isAnyway(face?.yes) ? "reject" : "approve" });');
  });
  it("'mark it reviewed' sends nothing out: it keeps its Y (OD-97)", () => {
    const { c, f } = faceOf(false, served({ far: "", rule: "this card only", source: "card" }));
    expect(f.yes).toMatchObject({ label: "Looks good: mark it reviewed", key: "Y", outward: false });
    expect(cardKeyAct(Y, c, f)).toEqual({ act: "press", button: f.yes });
    expect((f.yes!.run as { op: { far: string } }).op.far).toBe("");
  });
  it("a run that stopped half way: the server's line, 'Do the rest', and Leave it here", () => {
    const { f } = faceOf(false, served({ half: true, rule: "what is left of your yes", source: "half" }));
    expect(f.headline).toBe("Committed and pushed. Not done: open the PR (gh failed).");
    expect(f.yes?.label).toBe("Do the rest: open PR");
    expect(f.no).toMatchObject({ label: "Leave it here", run: { do: "op", op: { op: "dismiss" } } });
  });
  it("with no served card (an older server) the face is as before", () => {
    const c = webCard(false);
    expect(cardFace(c, "plain").review).toBeUndefined();
  });
});

describe("the review block and the chip line on the full card", () => {
  it("shut, one line says the files and the checks (w152); open, What changed with +/−, the checks head, and How far it goes · the rule", () => {
    const { c, f } = faceOf(false, served());
    const h = renderToStaticMarkup(createElement(DecisionCard, { card: c, face: f, onPress: () => {} }));
    expect(h).toContain("2 files changed, checks: all 2 passed");
    expect(h).not.toContain("src/export.ts");
    // Not said twice: no "What it did" / "Files" folds beside the block.
    expect(h).not.toContain(">What it did<");
    const open = renderToStaticMarkup(createElement(ReviewBlock, { review: f.review!, title: "csv-export", open: "", onOpen: () => {} }));
    expect(open).toContain("What changed");
    expect(open).toContain("src/export.ts");
    expect(open).toContain("+40");
    expect(open).toContain("all 2 passed");
    const chip = renderToStaticMarkup(createElement(FarChip, { review: f.review!, cardId: "x", onError: () => {} }));
    expect(chip).toContain("After Yes:");
    expect(chip).toContain("commit, push, open PR");
    expect(chip).toContain("· set for acme-api");
  });
  it("D on a card to check opens its first file in the card: the view does not change", () => {
    const { c, f } = faceOf(false, served());
    expect(cardKeyAct({ key: "d" }, c, f)).toEqual({ act: "file" });
    const view = squash(code("components/decisions/DecisionsView.tsx"));
    expect(view).toContain("if (face?.review?.files?.length) return void setOpenFile((n) => n + 1);");
  });
  it("a file's diff is cut to that file, and the box is at most 190px high", () => {
    const diff = [
      "diff --git a/src/export.ts b/src/export.ts",
      "--- a/src/export.ts",
      "+++ b/src/export.ts",
      "@@ -1 +1 @@",
      "-old",
      "+new",
      "diff --git a/src/money.ts b/src/money.ts",
      "+++ b/src/money.ts",
      "+cents",
    ].join("\n");
    const lines = fileDiff(diff, "src/export.ts").map((l) => l.text);
    expect(lines).toContain("+new");
    expect(lines).not.toContain("+cents");
    expect(squash(code("components/decisions/DecisionCard.css"))).toContain(".dcr-diff .dcr-diff-pre { max-height: 190px; }");
  });
  it("the checks head says a running check, and a failed one first", () => {
    expect(checksHead({ checks: [{ name: "a", detail: "", passed: true }, { name: "b", detail: "", passed: null, running: true }] })).toBe("passed · 1 still running");
    expect(checksHead({ checks: [{ name: "a", detail: "", passed: false }, { name: "b", detail: "", passed: true }] })).toBe("1 of 2 failed");
    expect(checksHead({ checks: [{ name: "a", detail: "", passed: false }, { name: "b", detail: "", passed: null, running: true }] })).toBe("1 of 1 failed · 1 still running");
    expect(checksHead({ checks: [{ name: "a", detail: "", passed: true }, { name: "b", detail: "", passed: true }] })).toBe("all 2 passed");
  });
  it("the overlap line finds the overlap card to decide the order", () => {
    const list = { cards: [{ id: "ov1", kind: "overlap", overlap: { sessions: ["csv-export", "billing"] } }] } as never;
    expect(overlapCardKey(list, "csv-export")).toBe("card:ov1");
    expect(overlapCardKey(list, "other")).toBe("");
  });
});

describe("the chip: this card only; the rule is the project's", () => {
  it("the five ends, the one in use checked, and the door to the rule", () => {
    const rv = served().review as never;
    const picked: Array<string | null> = [];
    const rule = vi.fn();
    const m = farMenu(rv, (f) => picked.push(f), rule) as Array<{ label: string; checked?: boolean; onSelect?: () => void; kind?: string }>;
    const rows = m.filter((x) => x.kind !== "group");
    expect(rows.map((x) => x.label)).toEqual([...OPTIONS.map((o) => o.label), "Change acme-api's rule…"]);
    expect(rows.find((x) => x.checked)?.label).toBe("commit, push, open PR");
    rows[0].onSelect!();
    expect(picked).toEqual([""]);
    rows[rows.length - 1].onSelect!();
    expect(rule).toHaveBeenCalled();
    expect(farWords(rv)).toBe("commit, push, open PR");
    expect(ruleDoorLabel({ project_name: "acme-api" })).toBe("Change acme-api's rule…");
  });
  it("a card with its own pick offers the way back to the rule", () => {
    const rv = served({ far: "", source: "card", rule: "this card only" }).review as never;
    const m = farMenu(rv, () => {}, null) as Array<{ label: string }>;
    expect(m.map((x) => x.label)).toContain("Back to the project's rule");
  });
  it("the chip posts to this card only, never the rule", () => {
    const chip = code("components/decisions/FarChip.tsx");
    expect(chip).toContain('"/api/carry/cards/" + encodeURIComponent(cardId)');
    expect(chip).not.toContain("/api/carry/rules");
  });
  it("a card whose ends can't change says how far without a chip", () => {
    const { f } = faceOf(false, served({ half: true, rule: "what is left of your yes", source: "half" }));
    const h = renderToStaticMarkup(createElement(FarChip, { review: f.review!, cardId: "x", onError: () => {} }));
    expect(h).toContain("After Yes:");
    expect(h).not.toContain("dc-far-chip");
  });
});

describe("Settings › the project › When you say it looks good", () => {
  const info = { options: OPTIONS, default: "pr", before: "as far as each session's own route goes (as before 1.0)" };
  it("says the rule, the default marked, and an updater's as-before", () => {
    expect(ruleValue(info, { far: "pr", source: "default" })).toBe("Commit, push, open PR (default)");
    expect(ruleValue(info, { far: "push", source: "project" })).toBe("Commit, push");
    expect(ruleValue(info, { far: "", source: "before" })).toBe("As far as each session's own route goes (as before 1.0)");
  });
  it("its menu lists the five ends in SPEC §9.3's words", () => {
    const m = ruleMenu({ ...info, seed: "new" }, { project: "p", name: "p", far: "pr", words: "", source: "default" }, () => {}) as Array<{ label: string }>;
    expect(m.map((x) => x.label)).toEqual(["Mark it reviewed", "Commit", "Commit, push", "Commit, push, open PR (default)", "Commit, push, open PR, merge when green"]);
  });
});

describe("the press says what it saw", () => {
  beforeEach(() => apiMock.mockClear());
  it("postVerdict sends far and the words with a Looks good", async () => {
    apiMock.mockResolvedValueOnce({ ok: true, shipping: null });
    await postVerdict("r1", "looks_good", undefined, { far: "pr", words: { label: "Looks good: commit, push, open PR", effect: "Pushes" } });
    const verdictCall = apiMock.mock.calls.find((c) => String(c[0]).endsWith("/verdict"))!;
    expect((verdictCall[1] as { json: unknown }).json).toEqual({ verdict: "looks_good", far: "pr", words: { label: "Looks good: commit, push, open PR", effect: "Pushes" } });
  });
  it("the run path passes them, and a refused press reads the list again", () => {
    const run = squash(code("lib/decisionsRun.ts"));
    expect(run).toContain('const seen = op.verdict === "looks_good" && op.far !== undefined ? { far: op.far, words: op.words } : undefined;');
    expect(run).toContain("if ((e as ApiError)?.status === 409) void queryClient.invalidateQueries({ queryKey: ONE_LIST_KEY });");
  });
});

describe("the review reworked (w152): one order, what you'd miss only", () => {
  const told = () => ({
    ...served(),
    story: "You asked it to let finance download invoices as a CSV file. It added the export and both checks pass.",
    project: { id: "p-inv", name: "Invoice export", proposed: false, statement: { id: "s2", n: 2, of: 6, text: "Finance can download a month of invoices as one CSV" }, behind: "2 more points wait behind it." },
    if_no_answer: { text: "Nothing happens, it waits. Point 2 waits with it." },
  });
  const html = () => {
    const { c, f } = faceOf(false, told() as never);
    return renderToStaticMarkup(createElement(DecisionCard, { card: c, face: f, onPress: () => {} }));
  };
  it("project line, headline, paragraph, Details, the answers, then If you don't answer", () => {
    const h = html();
    const at = (s: string) => h.indexOf(s);
    expect(at("dc-project")).toBeGreaterThan(-1);
    expect(at("dc-project")).toBeLessThan(at("dc-want"));
    expect(at("dc-want")).toBeLessThan(at("dc-story"));
    expect(at("dc-story")).toBeLessThan(at("dc-more-fold"));
    expect(at("dc-more-fold")).toBeLessThan(at("dc-actions"));
    expect(at("dc-actions")).toBeLessThan(at("dc-if-no"));
  });
  it("with a paragraph, how far Yes goes waits in Details with the files: the Yes says it already", () => {
    const h = html();
    expect(h).not.toContain("After Yes:");
    expect(h).toContain("Pushes feat/csv and opens a PR into main");
    expect(code("components/decisions/DecisionCard.tsx")).toMatch(/<div className="dc-more-body">[\s\S]{0,400}<FarChip/);
  });
});

describe("what nobody checked is said in plain view (w152)", () => {
  it("one short line names each claim nobody checked, whole", () => {
    expect(uncheckedLine({ checks: [{ name: "Export writes every invoice", passed: true }] } as never)).toBe("");
    expect(uncheckedLine({ checks: [{ name: "CHANGELOG.md has a 1.4.0 section." }, { name: "Every entry links its PR", passed: true }, { name: "Dates read 29 Dec" }] } as never)).toBe(
      "Not checked yet: CHANGELOG.md has a 1.4.0 section; Dates read 29 Dec."
    );
    expect(uncheckedLine({ checks: [{ name: "x", running: true }] } as never)).toBe("");
  });
  it("on the card, under the headline and above the shut Details", () => {
    const s = served();
    s.review.checks = [{ name: "Every entry links its PR", detail: "", passed: undefined as never }, ...s.review.checks];
    const { c, f } = faceOf(false, s);
    const h = renderToStaticMarkup(createElement(DecisionCard, { card: c, face: f, onPress: () => {} }));
    expect(h).toContain('<p class="dc-unchecked">');
    expect(h.replace(/<[^>]+>/g, "")).toContain("Not checked yet: Every entry links its PR.");
    expect(h.indexOf("dc-want")).toBeLessThan(h.indexOf("dc-unchecked"));
    expect(h.indexOf("dc-unchecked")).toBeLessThan(h.indexOf("dc-more-fold"));
  });
});
