/** The decision card (components/decisions/DecisionCard.tsx, T-031): one
 * component in two sizes, drawn from a card and its face.
 *
 * - full: head = agent logo 16 · session · "· 6 min ago" · ⋯, nothing else;
 *   the headline once; Look at; the folds closed with counts; No left, Yes
 *   right, each with its effect line; a failed stop's Run it again and Skip
 *   this stop as quiet buttons at the left of the same row (OD-51);
 * - compact: glyph · headline · ⋯ / Look at · No · Yes, the effect as Yes's
 *   tooltip and, from 480 px, a muted line; the quiet buttons in ⋯;
 * - no coloured edge or tint; "Do it anyway" is an amber outline, never
 *   filled; only the screen's first Yes is filled;
 * - keys Y/N/E/O/D/R on the focused card, with Y off on an outward Yes. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";
import type { ReviewCard } from "../components/todo/review/types";
import { code, css } from "./sourceText";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});
vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})), instApi: vi.fn(async () => ({})), ApiError: class extends Error {} }));

const { decisionCards } = await import("../lib/decisions");
const { cardFace } = await import("../lib/cardFace");
const { DecisionCard, cardKeyAct, cardAgent, isAnyway } = await import("../components/decisions/DecisionCard");
const { kindGlyph, KIND_GLYPH } = await import("../components/decisions/DecisionIcons");
type Props = Parameters<typeof DecisionCard>[0];

const NOW = Math.floor(Date.now() / 1000);
const inst = (title: string, extra: Partial<Instance> = {}) =>
  ({ title, program: "claude", provider: "claude", status: "running", started: true, stage: "agent", activity: "idle", activity_since: NOW - 360, diff_stat: null, workspace_missing: false, last_turn: null, ...extra }) as Instance;
const halted = (title: string) =>
  inst(title, {
    flight: { id: "f-" + title, plan_name: "Ship it", cursor: 0, total: 2, state: "halted", step: { id: "s1", kind: "command", title: "Run the tests", state: "failed", actor: "agent" } } as unknown as Instance["flight"],
  });
const review = (session: string, fail: boolean): ReviewCard =>
  ({
    id: "c-" + session,
    session,
    title: "Invoices can now be downloaded as a CSV file",
    branch: "feat/" + session,
    base: "main",
    ahead: 1,
    diff: { files: 2, added: 48, removed: 3 },
    pr: null,
    finished_at: NOW - 360,
    claims: [
      { text: "Export writes every invoice", evidence: { result: "pass" } },
      { text: "Amounts keep two decimals", evidence: { result: fail ? "fail" : "pass" } },
    ],
    steps: [{ text: "Invoices → Export CSV.", expect: "Do the amounts keep two decimals?" }],
    verdict: { state: "open" },
    check: null,
  }) as unknown as ReviewCard;

const csvInst = (depth = "pr") => inst("csv-export", { autopilot: { depth } as unknown as Instance["autopilot"] });
const csvCard = (fail = true, depth = "pr") => decisionCards({ instances: [csvInst(depth)], reviews: [review("csv-export", fail)] }).find((c) => c.kind === "ready_to_check")!;
const failedStop = () => decisionCards({ instances: [halted("api")] }).find((c) => c.kind === "halted")!;

function html(card: ReturnType<typeof failedStop>, extra: Partial<Props> = {}, instances: Instance[] = [csvInst(), halted("api")]) {
  return renderToStaticMarkup(createElement(DecisionCard, { card, face: cardFace(card), instances, now: Date.now(), onPress: () => {}, onOpen: () => {}, ...extra }));
}
const head = (h: string) => h.slice(h.indexOf('<header class="dc-head-row">'), h.indexOf("</header>"));

describe("the full card", () => {
  it("reads like SPEC §6.1: logo · session · when · ⋯; one headline; Look at; closed folds; two buttons that say what they do", () => {
    const card = csvCard();
    const h = html(card);
    expect(h).toMatch(/<article class="dc-card" data-kind="ready_to_check" data-tone="done"[^>]*data-size="full"/);
    // The head: the agent's own logo at 16, the session, the time, ⋯.
    expect(head(h)).toMatch(/^<header class="dc-head-row"><img class="mf-agent-logo dc-head-mark" data-agent="claude" src="\/agents\/claude.svg" width="16" height="16"/);
    expect(head(h)).toMatch(/<button type="button" class="dc-session"[^>]*>csv-export<\/button><span class="dc-ago"[^>]*>· 6 min ago<\/span>/);
    expect(head(h)).toMatch(/aria-label="More for csv-export"/);
    // No product name, no verb, no branch or repo, no kind glyph, no dot.
    for (const gone of [">Claude Code<", "finished", "asked", "feat/csv-export", "dc-icon", "dc-dot", "mf-chip"]) expect(head(h), gone).not.toContain(gone);
    // The headline once.
    expect(h.match(/<h2 class="dc-want">/g)).toHaveLength(1);
    // One thing to look at: the failing claim.
    // No label: the line says what it is (only a command or a file has one).
    expect(h).not.toContain("dc-look-label");
    expect(h).toMatch(/<div class="dc-look">[\s\S]*?<span class="dc-look-text">Amounts keep two decimals — its own check of this failed<\/span>/);
    // Four closed folds, the counts on the fold.
    const folds = [...h.matchAll(/class="dc-fold" aria-expanded="false">[\s\S]*?<\/svg><\/span>([^<]+)/g)].map((m) => m[1]);
    expect(folds).toEqual(["What it did", "Files", "How to check", "Details"]);
    expect(h).toMatch(/What it did<span class="dc-fold-counts"><span class="dc-fold-ok">1<svg[\s\S]*?<\/svg><\/span><span class="dc-fold-bad">1<svg/);
    expect(h).toMatch(/Files<span class="dc-fold-counts">2 · <span class="dc-add">\+48<\/span> <span class="dc-del">−3<\/span>/);
    expect(h).not.toContain("dc-fold-body");
    // No left, Yes right, each with what it will do.
    expect(h.indexOf("dc-btn dc-no")).toBeLessThan(h.indexOf("dc-btn dc-yes"));
    expect(h).toMatch(/<span class="dc-btn-label">Not quite…<\/span><kbd>N<\/kbd><\/span><span class="dc-btn-effect">You say why and the agent fixes it<\/span>/);
    expect(h).toMatch(/<span class="dc-btn-label">Do it anyway: commit, push, open PR<\/span><span class="dc-btn-click">no key<\/span><\/span><span class="dc-btn-effect">[^<]+<\/span>/);
  });

  it("a failed check: Do it anyway is an amber outline, never the filled button", () => {
    const h = html(csvCard(true));
    expect(isAnyway(cardFace(csvCard(true)).yes)).toBe(true);
    expect(h).toMatch(/class="btn btn-secondary dc-btn dc-yes dc-approve dc-yes-anyway"/);
    expect(h).not.toContain("btn-primary");
    // Every check passed: the Yes is the filled one.
    const ok = html(csvCard(false));
    expect(isAnyway(cardFace(csvCard(false)).yes)).toBe(false);
    expect(ok).toMatch(/class="btn btn-primary dc-btn dc-yes dc-approve"[^>]*>[\s\S]*?Looks great: commit, push, open PR/);
    const sheet = css("components/decisions/DecisionCard.css");
    expect(sheet).toMatch(/\.dc-card \.dc-actions \.btn\.dc-yes\.dc-yes-anyway \{[^}]*border-color: var\(--attn\);/);
  });

  it("only the screen's first Yes is filled: primary={false} draws an outline", () => {
    const h = html(csvCard(false), { primary: false });
    expect(h).not.toContain("btn-primary");
    expect(h).toMatch(/class="btn btn-secondary dc-btn dc-yes dc-approve dc-yes-outline"/);
  });

  it("a failed stop: Run it again · Skip this stop as a small row above, then Stop here… and Please fix it as the pair every card has (judge 5 daily 6)", () => {
    const h = html(failedStop());
    // The quiet row comes first, a row of its own.
    const quiet = h.slice(h.indexOf('<div class="dc-quiet-row">'), h.indexOf('<div class="dc-actions">'));
    expect(h.indexOf('<div class="dc-quiet-row">')).toBeGreaterThan(-1);
    expect(quiet).toMatch(/class="btn btn-ghost dc-quiet"[^>]*data-key="R"[^>]*>Run it again<kbd>R<\/kbd>/);
    expect(quiet).toContain("Skip this stop");
    // The pair holds only No and Yes, side by side, as on a review card.
    const pair = h.slice(h.indexOf('<div class="dc-actions">'));
    expect(pair).not.toContain("dc-quiet");
    expect(pair).not.toContain("dc-sp");
    expect(pair).toMatch(/^<div class="dc-actions"><button type="button" class="btn btn-secondary dc-btn dc-no[^"]*"[\s\S]*?Stop here…[\s\S]*?<\/button><button type="button" class="btn btn-primary dc-btn dc-yes dc-approve"[\s\S]*?Please fix it/);
    // They are not also in ⋯.
    expect(head(h)).not.toContain("Run it again");
  });
});

describe("the compact card", () => {
  it("two lines: glyph · headline · ⋯ / Look at · No · Yes; the quiet buttons go in ⋯", () => {
    const h = html(failedStop(), { size: "compact" });
    expect(h).toMatch(/<div class="dcc-box" data-size="compact"><article class="dcc" data-kind="halted" data-tone="failed"[^>]*tabindex="0"/);
    expect(h).toMatch(/<span class="dcc-glyph" data-tone="failed"><svg[^>]*data-icon="k-failed"/);
    expect(h).toMatch(/<span class="dcc-hl" title="[^"]+">/);
    expect(h).not.toContain("dc-quiet");
    expect(h).toMatch(/title="More: Run it again · Skip this stop[^"]*"/);
    // Both buttons, No first, Yes the filled one; the effect is Yes's tooltip.
    expect(h).toMatch(/<span class="dcc-acts"><button type="button" class="btn btn-secondary btn-sm dcc-no"[^>]*>Stop here…<svg[\s\S]*?<\/svg><\/button><button type="button" class="btn btn-primary btn-sm dcc-yes" title="Please fix it → The agent fixes it, then “Run the tests” runs again"[^>]*>Please fix it<\/button>/);
    // The effect line, written as the word, an arrow and the sentence.
    expect(h).toContain('<span class="dcc-eff" aria-hidden="true">Please fix it → The agent fixes it, then “Run the tests” runs again</span>');
    // No head unless asked (List mode).
    expect(h).not.toContain("dc-head-row");
    expect(html(failedStop(), { size: "compact", head: true })).toMatch(/<header class="dc-head-row dcc-head"><img class="mf-agent-logo dc-head-mark" data-agent="claude"[^>]*\/><button type="button" class="dc-session"[^>]*>api<\/button>/);
  });

  it("the effect line shows from 480 px wide only; under that it is the tooltip; at 380 px the buttons take their own row", () => {
    const sheet = css("components/decisions/DecisionCard.css");
    expect(sheet).toMatch(/\.dcc-box \{\s*container-type: inline-size;/);
    expect(sheet).toMatch(/\.dcc-eff \{\s*display: none;/);
    expect(sheet).toMatch(/@container \(min-width: 460px\) \{[\s\S]*?\.dcc-eff \{\s*display: block;/);
    // Below 680 px the words have the whole width and the answers their own
    // row; the ⋯ never shares the answers' column (a tile's headline was
    // squeezed to 110 px beside them).
    expect(sheet).toMatch(/"glyph hl hl more"\s*"\. look look look"\s*"\. acts acts acts"/);
    expect(sheet).toMatch(/@container \(min-width: 680px\) \{[\s\S]*?"\. look acts acts"/);
    expect(sheet).toMatch(/@container \(max-width: 380px\) \{\s*\.dcc-acts \{\s*justify-content: flex-start;/);
    expect(sheet).toMatch(/\.dcc \{[^}]*min-height: 52px;/);
  });

  it("a compact review whose check failed: the same words, the amber outline, no key", () => {
    const h = html(csvCard(true), { size: "compact" });
    expect(h).toMatch(/class="btn btn-secondary btn-sm dcc-yes dc-yes-anyway"[^>]*data-outward="true"[^>]*>Do it anyway: commit, push, open PR</);
    expect(h).not.toContain("btn-primary");
  });
});

describe("colour only in the status icons", () => {
  it("no coloured edge, band or tint on either size", () => {
    const sheet = css("components/decisions/DecisionCard.css");
    expect(sheet).not.toMatch(/border-left|inset 3px|tint/);
    // A ::before here is only a hit area (styles/base.css): it moves its
    // edges and paints nothing.
    for (const m of sheet.matchAll(/::before\s*\{([^}]*)\}/g)) expect(m[1]).toMatch(/^\s*((top|bottom|left|right): [^;]+;\s*)+$/);
    expect(sheet).toMatch(/\.dcc \{[^}]*background: var\(--panel\);/);
  });

  it("each kind has the spec's glyph, from the one icon set", () => {
    expect(KIND_GLYPH.permission).toBe("k-permission");
    expect(KIND_GLYPH.halted).toBe("k-failed");
    expect(KIND_GLYPH.ready_to_check).toBe("k-review");
    expect(KIND_GLYPH.route_paused).toBe("k-paused");
    expect(KIND_GLYPH.agent_stopped).toBe("st-offline");
    expect(kindGlyph("permission", true)).toBe("check");
    // No hand-drawn icon paths left in the card's files.
    for (const f of ["components/decisions/DecisionCard.tsx", "components/decisions/DecisionIcons.tsx"]) expect(code(f), f).not.toMatch(/<path |<svg /);
  });
});

describe("keys on the focused card", () => {
  const k = (key: string, shiftKey = false) => ({ key, shiftKey });

  it("Y and N press its two buttons; R runs a failed stop again; E folds; O opens; D the diff", () => {
    const card = failedStop();
    const face = cardFace(card);
    expect(cardKeyAct(k("y"), card, face)).toEqual({ act: "press", button: face.yes });
    expect(cardKeyAct(k("N"), card, face)).toEqual({ act: "press", button: face.no });
    expect(cardKeyAct(k("r"), card, face)).toMatchObject({ act: "press", button: { label: "Run it again" } });
    expect(cardKeyAct(k("e"), card, face)).toEqual({ act: "details" });
    expect(cardKeyAct(k("o"), card, face, { canOpen: true })).toEqual({ act: "open" });
    expect(cardKeyAct(k("o"), card, face)).toBeNull();
    expect(cardKeyAct(k("d"), { hasDiff: true }, face)).toMatchObject({ act: "press", button: { run: { do: "diff" } } });
    expect(cardKeyAct(k("d"), { hasDiff: false }, { ...face, extras: [] })).toBeNull();
    expect(cardKeyAct(k("q"), card, face)).toBeNull();
  });

  it("Y never sends work out: on an outward Yes it only says so; N cancels an are-you-sure", () => {
    const card = csvCard(false);
    const face = cardFace(card);
    expect(face.yes?.outward).toBe(true);
    expect(cardKeyAct(k("y"), card, face)).toMatchObject({ act: "say", line: expect.stringContaining("sends work out") });
    expect(cardKeyAct(k("y"), card, face, { confirming: true })).toEqual({ act: "none" });
    expect(cardKeyAct(k("n"), card, face, { confirming: true })).toEqual({ act: "cancel" });
  });

  it("the card finds its agent by session, here or on another device", () => {
    expect(cardAgent({ title: "api", device: "" }, [inst("api", { provider: "codex" })])).toBe("codex");
    expect(cardAgent({ title: "api", device: "mini" }, [inst("mini::api", { provider: "aider" })])).toBe("aider");
    expect(cardAgent({ title: "", device: "" }, [inst("api")])).toBe("");
  });
});
