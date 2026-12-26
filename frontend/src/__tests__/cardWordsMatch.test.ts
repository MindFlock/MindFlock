/** Every button on the desktop's prompt cards says what it really presses —
 * the desktop half of tests/unit/test_card_words_match.py, over the same
 * recorded prompts (fixtures/recordedPrompts.json: every provider's screens
 * in tests/unit/data/dialogs as GET /dialog serves them; the Python test
 * keeps the copy current). lib/decisions builds the card, lib/cardFace its
 * words, in every word set; then each button that presses one of the
 * prompt's options is held to its words, and an effect line that quotes the
 * prompt quotes the option really pressed. */

import { describe, expect, it, vi } from "vitest";
import type { Dialog, DialogOption, Instance } from "../api/types";
import prompts from "./fixtures/recordedPrompts.json";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});

const { decisionCards } = await import("../lib/decisions");
const { cardFace, CARD_WORDS, WORD_SETS } = await import("../lib/cardFace");
const { PLAN_ROLE_WORDS } = await import("../lib/planPrompt");
const { isTrustPrompt } = await import("../lib/promptTruth");

const { normDialog } = await import("../lib/flockActions");

const NOW = 1_797_000_000;
// As the app reads them: every dialog the desktop gets goes through
// normDialog (GET /dialog, the row's pushed copy).
const RAW = prompts as Record<string, { plan?: unknown }>;
const ALL: Record<string, Dialog> = Object.fromEntries(Object.entries(prompts as Record<string, unknown>).map(([k, v]) => [k, normDialog(v)]));
const inst = (d: Dialog) =>
  ({
    title: "t",
    program: "claude",
    provider: "claude",
    status: "running",
    started: true,
    stage: "agent",
    activity: "clarify",
    activity_since: NOW,
    diff_stat: null,
    workspace_missing: false,
    last_turn: null,
    asking: { kind: "dialog", text: null, ts: NOW, dialog_id: d.id, parsed: true, source: null, ...(d.kind === "select" ? { select: true } : {}) },
  }) as unknown as Instance;

const ONCE = new Set(WORD_SETS.map((s) => CARD_WORDS.permission[s][0]));
const NO = new Set(WORD_SETS.map((s) => CARD_WORDS.permission[s][1]));
const STANDING = ["don't ask again", "do not ask again", "always", "allow all", "for this session", "during this session", "for this conversation", "in the future", "auto-accept", "auto mode", "bypass", "trust"];
const SESSION = /\b(?:this|the current) (?:session|conversation)\b/i;
const QUITS = /\b(exit|quit)\b/i;
const ROLE_OF = new Map(Object.entries(PLAN_ROLE_WORDS).map(([role, [label]]) => [label, role]));

function agrees(kind: string, label: string, o: DialogOption, d: Dialog): boolean {
  const text = o.label.toLowerCase().replace(/’/g, "'");
  if (kind === "plan_prompt") {
    const role = ROLE_OF.get(label.replace("Start fresh", "Start"));
    return !!role && d.plan?.choices.find((c) => c.key === o.key)?.role === role;
  }
  if (ONCE.has(label)) return o.kind === "yes" && !isTrustPrompt(d.question, o) && !STANDING.some((h) => text.includes(h));
  if (NO.has(label)) return o.kind === "no" && !QUITS.test(text);
  if (label === "Allow always") return o.kind === "always" && !SESSION.test(text);
  if (label === "Allow for this session") return o.kind === "always" && SESSION.test(text);
  if (label === "Trust this folder") return o.kind === "yes";
  if (label === "Quit") return o.kind === "no" && QUITS.test(text);
  // A prompt's own answer by its own words (a choice's row, ⋯'s others).
  return label.replace(/…$/, "") === o.label.replace(/\s*\(esc\)\s*$/i, "").trim();
}

describe("every recorded prompt's desktop card", () => {
  const names = Object.keys(ALL);
  it("covers every provider", () => {
    const prefixes = new Set(names.map((n) => n.split("_")[0]));
    for (const p of ["claude", "claude2", "codex", "aider", "antigravity", "cline", "copilot", "goose", "opencode"]) expect(prefixes.has(p), p).toBe(true);
    expect(names.length).toBeGreaterThan(80);
  });

  for (const name of names)
    it(name + ": each button presses what it says", () => {
      const d = ALL[name];
      const card = decisionCards({ instances: [inst(d)], dialogs: { t: d } })[0];
      expect(card, name).toBeTruthy();
      // A prompt the server reads as a plan is a plan card here too.
      if (RAW[name].plan) expect(card.kind, name).toBe("plan_prompt");
      for (const set of WORD_SETS) {
        const f = cardFace(card, set);
        const keyOf = (run: { do: string; key?: string }) =>
          run.do === "pick" ? run.key : run.do === "approve" && card.approve.op?.op === "answer" ? card.approve.op.key : run.do === "reject" && card.reject.op?.op === "answer" ? card.reject.op.key : run.do === "say" && card.steer.op?.op === "answer_then_send" ? card.steer.op.key : undefined;
        const buttons = [f.yes, f.no, ...f.extras, ...f.rows].filter(Boolean) as Array<{ label: string; effect?: string; desc?: string; run: { do: string; key?: string } }>;
        for (const b of buttons) {
          const key = keyOf(b.run);
          if (!key) continue;
          const o = d.options.find((x) => x.key === key);
          expect(o, name + ": " + b.label + " presses " + key).toBeTruthy();
          expect(agrees(card.kind, b.label, o!, d), name + " (" + set + "): “" + b.label + "” presses “" + o!.key + ". " + o!.label + "” (" + o!.kind + ")").toBe(true);
          const quoted = /Answers “(.+)”/.exec(b.effect || b.desc || "");
          if (quoted) expect([o!.label, o!.key + ". " + o!.label], name + ": " + b.label).toContain(quoted[1]);
        }
      }
    });
});

// The pane's strip and the ask sheet draw a prompt's own options
// (components/AnswerStrip): the sheet's Yes/No pair and each option's short
// label are held to the same promise.
const { optionLabel, pairWords, yesNoPair } = await import("../components/AnswerStrip");
// The prompts the server reads as plans (whatever the reader kept).
const RAW_PLAN = new Set(Object.keys(ALL).filter((n) => RAW[n].plan).map((n) => ALL[n]));

function stripAgrees(label: string, o: DialogOption, d: Dialog): boolean {
  const text = o.label.toLowerCase().replace(/’/g, "'");
  const role = ROLE_OF.get(label.replace(/…$/, "…").replace("Start fresh", "Start"));
  // A plan's buttons say how it starts, in the plan card's words, never a
  // permission's "Yes" or "Always".
  if (d.plan || RAW_PLAN.has(d) || role || label === "Keep planning") return d.plan?.choices.find((c) => c.key === o.key)?.role === (role || (label === "Keep planning" ? "keep" : "?"));
  if (ONCE.has(label) || label === "Yes, once") return o.kind === "yes" && !isTrustPrompt(d.question, o) && !STANDING.some((h) => text.includes(h));
  if (label === "Yes") return o.kind === "yes";
  if (NO.has(label) || label === "No…" || label === "No, say why…") return o.kind === "no" && !QUITS.test(text);
  if (label === "Always" || label === "Yes, don't ask again") return o.kind === "always" && !SESSION.test(text);
  if (label === "This session" || label === "Yes, for this session") return o.kind === "always" && SESSION.test(text);
  if (label === "Trust this folder") return o.kind === "yes";
  if (label === "Quit") return o.kind === "no" && QUITS.test(text);
  if (label === "Don't trust it") return o.kind === "no" && !QUITS.test(text);
  // Its own words, cut to fit.
  const own = o.label.replace(/\s*\(esc\)\s*$/i, "").trim();
  return own === label || (label.endsWith("…") && own.startsWith(label.slice(0, -1)));
}

describe("every recorded prompt's own buttons (pane strip, ask sheet)", () => {
  for (const [name, d] of Object.entries(ALL)) {
    if (!d.parsed || d.kind === "select") continue;
    it(name + ": each label and the sheet's pair say what they press", () => {
      for (const v of ["rail", "bell", "thread"] as const)
        for (const o of d.options) {
          const label = optionLabel(o, v, d);
          expect(stripAgrees(label, o, d), name + " (" + v + "): “" + label + "” presses “" + o.key + ". " + o.label + "” (" + o.kind + ")").toBe(true);
        }
      const pair = yesNoPair(d);
      if (!pair) return;
      for (const set of WORD_SETS) {
        const w = pairWords(d, set);
        expect(stripAgrees(w.yes, pair.yes, d), name + " (" + set + "): sheet Yes “" + w.yes + "” presses “" + pair.yes.label + "”").toBe(true);
        expect(stripAgrees(w.no, pair.no, d), name + " (" + set + "): sheet No “" + w.no + "” presses “" + pair.no.label + "”").toBe(true);
        for (const [b, eff] of [[pair.yes, w.yesDoes], [pair.no, w.noDoes]] as const) {
          const quoted = /Answers “(.+)”/.exec(eff);
          if (quoted) expect([b.label, b.key + ". " + b.label], name).toContain(quoted[1]);
        }
      }
    });
  }
});
