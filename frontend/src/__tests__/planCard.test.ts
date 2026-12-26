/** The plan card (lib/planPrompt, components/decisions/PlanCard; judge
 * finding 1 of docs/qa/1.0-judge-first-time.md): an agent's plan waiting for
 * a go is not a permission. The plan is on the card, the title says so in
 * plain words, and every button says what it really sends. */

import { describe, expect, it, vi } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import type { Dialog, DialogPlan, Instance } from "../api/types";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});

const { decisionCards, withPresence } = await import("../lib/decisions");
const { cardFace, WORD_SETS } = await import("../lib/cardFace");
const P = await import("../lib/planPrompt");
const { PlanBlock } = await import("../components/decisions/PlanCard");

const NOW = 1_797_000_000;
const inst = (title: string, extra: Partial<Instance> = {}) =>
  ({ title, program: "claude", provider: "claude", status: "running", started: true, stage: "agent", activity: "clarify", activity_since: NOW, diff_stat: null, workspace_missing: false, last_turn: null, asking: { kind: "dialog", text: null, ts: NOW, dialog_id: "d1", parsed: true, source: null }, ...extra }) as Instance;

const PLAN_TEXT = "# Per-key rate limiter\n\n## Steps\n1. Add a token bucket in `app/ratelimit.py`.\n2. Answer 429 with Retry-After.\n   - test the header\n\n```python\nbucket = TokenBucket(10)\n```";
// What the server sends for Claude Code 2.1.358's prompt (core/plan_card.py).
const plan = (extra: Partial<DialogPlan> = {}): DialogPlan => ({
  text: PLAN_TEXT,
  title: "Per-key rate limiter",
  source: "agent",
  found: true,
  cut: false,
  choices: [
    { key: "1", label: "Yes, clear context and auto-accept edits", role: "auto", fresh: true },
    { key: "2", label: "Yes, auto-accept edits", role: "auto", fresh: false },
    { key: "3", label: "Yes, manually approve edits", role: "manual", fresh: false },
    { key: "4", label: "No, keep planning", role: "keep", fresh: false },
  ],
  ...extra,
});
const dialog = (p: DialogPlan = plan()): Dialog => ({
  id: "d1",
  parsed: true,
  kind: "dialog",
  question: "Ready to code? Would you like to proceed?",
  command: null,
  options: p.choices.map((c) => ({ key: c.key, label: c.label, kind: c.role === "keep" ? "no" : c.role === "manual" ? "yes" : "always" })),
  plan: p,
});
const card = (p?: DialogPlan) => decisionCards({ instances: [inst("rate-limit-plan")], dialogs: { "rate-limit-plan": dialog(p) } })[0];

describe("the plan card", () => {
  it("is a plan, titled in plain words with the plan's own title, never a permission", () => {
    const c = card();
    expect(c.kind).toBe("plan_prompt");
    expect(c.want).toBe("Wants to start on this plan: Per-key rate limiter");
    expect(c.prep.agentPlan?.text).toBe(PLAN_TEXT);
    const f = cardFace(c);
    expect(f.headline).toBe("Wants to start on this plan: Per-key rate limiter");
    const words = JSON.stringify([f.headline, f.yes, f.no, f.extras]);
    expect(words).not.toMatch(/permission|just this once/i);
  });

  it("Yes presses the careful choice and names it; its effect quotes the prompt's own words", () => {
    const c = card();
    expect(c.approve.op).toEqual({ op: "answer", key: "3" });
    for (const set of WORD_SETS) {
      const f = cardFace(c, set);
      expect(f.yes?.label).toBe("Start, and ask before each edit");
      expect(f.yes?.effect).toBe("It starts on this plan and asks you before it changes each file. Answers “3. Yes, manually approve edits”");
      expect(f.yes?.key).toBe("Y");
    }
  });

  it("No is Keep planning…, with a note that reaches the agent", () => {
    const c = card();
    expect(c.steer.op).toEqual({ op: "answer_then_send", key: "4" });
    const f = cardFace(c);
    expect(f.no?.label).toBe("Keep planning…");
    expect(f.no?.note?.ask).toMatch(/plans again/);
    expect(f.no?.effect).toMatch(/Answers “4. No, keep planning”, then your note$/);
  });

  it("the other ways to start are one click away in ⋯, each by what it does", () => {
    const f = cardFace(card());
    const picks = f.extras.filter((b) => b.run.do === "pick").map((b) => [b.label, (b.run as { key: string }).key]);
    expect(picks).toEqual([
      ["Start fresh, and edit without asking", "1"],
      ["Start, and edit without asking", "2"],
    ]);
    expect(f.extras.some((b) => b.run.do === "open")).toBe(true);
  });

  it("a prompt with only standing modes picks none: each way to start is a row", () => {
    const only = plan({
      choices: [
        { key: "1", label: "Yes, and auto-accept edits", role: "auto", fresh: false },
        { key: "2", label: "Yes, and bypass permissions", role: "bypass", fresh: false },
        { key: "3", label: "No, keep planning", role: "keep", fresh: false },
      ],
    });
    const f = cardFace(card(only));
    expect(f.yes).toBeNull();
    expect(f.rows.map((r) => [r.label, r.run])).toEqual([
      ["Start, and edit without asking", { do: "pick", key: "1" }],
      ["Start, and never ask", { do: "pick", key: "2" }],
    ]);
  });

  it("a session that went down asks it again in words, never a silent keypress", () => {
    const c = withPresence(card(), "down", { repo: "acme-api", repoPath: "/src/acme-api", branch: "", provider: "claude", revive: "Restart" });
    expect(c.approve.op).toEqual({ op: "revive_send", text: "Yes, start on the plan you made, and ask me before each edit." });
  });

  it("the server's words match: the same table on both sides", () => {
    expect(P.planChoiceWords({ key: "2", label: "Yes, and manually approve edits", role: "manual", fresh: false })).toEqual([
      "Start, and ask before each edit",
      "It starts on this plan and asks you before it changes each file. Answers “2. Yes, and manually approve edits”",
    ]);
  });
});

describe("the plan itself", () => {
  it("reads headings, lists with their depth, and code", () => {
    const b = P.planBlocks(PLAN_TEXT);
    expect(b[0]).toEqual({ kind: "h", level: 1, text: "Per-key rate limiter" });
    expect(b.filter((x) => x.kind === "li").map((x) => (x.kind === "li" ? [x.mark, x.depth] : null))).toEqual([
      ["1.", 0],
      ["2.", 0],
      ["•", 1],
    ]);
    expect(b.find((x) => x.kind === "code")).toEqual({ kind: "code", lang: "python", text: "bucket = TokenBucket(10)" });
  });

  it("shows on the card as text, never markup", () => {
    const html = renderToStaticMarkup(createElement(PlanBlock, { plan: plan({ text: "# T\n- <img src=x onerror=alert(1)>" }) }));
    expect(html).toContain("&lt;img src=x");
    expect(html).not.toContain("<img");
  });

  it("a long plan scrolls inside the card and offers Show all", () => {
    const long = Array.from({ length: 120 }, (_, i) => "- step " + (i + 1)).join("\n");
    const html = renderToStaticMarkup(createElement(PlanBlock, { plan: plan({ text: long }) }));
    expect(html).toContain("Show all 120 lines");
    const short = renderToStaticMarkup(createElement(PlanBlock, { plan: plan() }));
    expect(short).not.toContain("Show all");
  });

  it("a plan it could not read is said plainly, with Open the session", () => {
    const html = renderToStaticMarkup(createElement(PlanBlock, { plan: plan({ text: "", found: false, source: null, title: "" }), onOpen: () => {} }));
    expect(html).toContain(P.PLAN_MISSING);
    expect(html).toContain("Open the session");
    expect(cardFace(card(plan({ text: "", found: false, source: null, title: "" }))).headline).toBe("Wants to start on this plan");
  });

  it("says where it came from when that matters", () => {
    expect(P.planNote(plan({ source: "screen" }))).toBe(P.PLAN_FROM_SCREEN);
    expect(P.planNote(plan({ cut: true }))).toBe(P.PLAN_CUT);
    expect(P.planNote(plan())).toBe("");
  });
});

describe("the plan said elsewhere: voice and the row", async () => {
  const { dialogSpeech, dialogChoices } = await import("../lib/voiceDesktop");
  const { deriveSessionState } = await import("../lib/sessionState");

  it("voice says what the plan wants and what yes and no do, never permission", () => {
    const said = dialogSpeech("rate-limit-plan", dialog());
    expect(said).toBe("rate-limit-plan wants to start on its plan: Per-key rate limiter. Say yes to start, asking before each edit, or no to keep planning.");
    expect(said.toLowerCase()).not.toMatch(/permission|always/);
    expect(dialogSpeech("", dialog())).toMatch(/^Wants to start on its plan: /);
    const standingOnly = { ...dialog(), options: dialog().options.filter((o) => o.kind !== "yes") };
    expect(dialogChoices(standingOnly)).toBe("Say no to keep planning, or answer it on the screen.");
  });

  it("the row's line says it wants to start on its plan", () => {
    const asking = { kind: "dialog" as const, text: null, ts: NOW, dialog_id: "d1", parsed: true, source: null, dialog: dialog() };
    expect(deriveSessionState(inst("p", { asking })).hint).toBe("The agent wants to start on its plan — answer it in its pane or from To-do");
    const { plan: _p, ...bare } = dialog();
    expect(deriveSessionState(inst("p", { asking: { ...asking, dialog: bare } })).hint).toBe("The agent asks permission — answer it in its pane or from To-do");
  });
});

describe("the plan reaches the desktop's own read of the prompt", async () => {
  const { normDialog } = await import("../lib/flockActions");

  it("normDialog keeps the server's plan, checked against the prompt's answers", () => {
    const raw = JSON.parse(JSON.stringify(dialog()));
    const d = normDialog(raw);
    expect(d.plan?.title).toBe("Per-key rate limiter");
    expect(d.plan?.choices.map((c) => c.role)).toEqual(["auto", "auto", "manual", "keep"]);
    expect(decisionCards({ instances: [inst("t")], dialogs: { t: d } })[0].kind).toBe("plan_prompt");
    // A reading that names an answer the prompt does not have is dropped.
    raw.plan.choices[0].key = "9";
    expect(normDialog(raw).plan).toBeUndefined();
    raw.plan.choices[0].key = "1";
    raw.plan.choices[0].role = "yolo";
    expect(normDialog(raw).plan).toBeUndefined();
  });
});

describe("the sidebar row on a plan", async () => {
  const { rowStatus } = await import("../components/sidebar/rowStatus");
  const { deriveSessionState } = await import("../lib/sessionState");

  it("says it wants to start on its plan, never the plan's first lines as a question", () => {
    const asking = { kind: "dialog" as const, text: null, ts: NOW, dialog_id: "d1", parsed: true, source: null, dialog: { ...dialog(), question: "# Per-key rate limiter — ## Steps. Would you like to proceed?" } };
    const i = inst("rate-limit-plan", { asking });
    const s = rowStatus(i, deriveSessionState(i));
    expect(s.line).toBe("Wants to start on its plan: Per-key rate limiter");
    expect(s.tip).toBe("Asks you · wants to start on its plan");
  });
});
