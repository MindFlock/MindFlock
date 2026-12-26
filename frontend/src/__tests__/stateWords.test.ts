/** ONE table of state words and tones (pass-1 judge M1, M2): lib/stateWords
 * is the table of .100x common.md, and the chip code reads it. */

import { describe, expect, it } from "vitest";
import { css } from "./sourceText";
import {
  ACTION_WORDS,
  NEED_YOU_COUNT_CLASS,
  STATE_WORDS,
  askWordKey,
  chipOf,
  chipSaidWords,
  toneClass,
  toneOf,
  withoutChipWords,
} from "../lib/stateWords";
import { REASON_LABEL, STATE_LABEL, flightYouLabel } from "../lib/sessionState";

describe("the words table", () => {
  it("is common.md's table, word for word", () => {
    const table = Object.fromEntries(Object.entries(STATE_WORDS).map(([k, v]) => [k, [v.label, v.tone, v.needsYou]]));
    expect(table).toEqual({
      permission: ["Asks permission", "attention", true],
      question: ["Question", "attention", true],
      your_step: ["Your turn", "attention", true],
      paused: ["Paused", "attention", true],
      halted: ["Step failed", "failed", true],
      offline: ["Agent closed", "failed", false],
      couldnt_start: ["Couldn't start", "failed", false],
      trying_again: ["Trying again", "quiet", false],
      working: ["Working", "working", false],
      idle: ["Awaiting task", "quiet", false],
      ready_to_check: ["Ready to check", "quiet", false],
    });
    expect(Object.values(ACTION_WORDS)).toEqual(["Answer", "Done", "Carry on", "Run it again", "Skip", "Restart", "Open"]);
    // No action word carries an ellipsis: that is the call site's, when the
    // button opens a further choice.
    for (const w of Object.values(ACTION_WORDS)) expect(w).not.toMatch(/…|\.\.\./);
  });

  it("is where sessionState's words come from", () => {
    expect(REASON_LABEL.question).toBe(STATE_WORDS.question.label);
    // The chip of a stop waiting on you (REASON_LABEL.flight_you is the
    // phone's mirror word, never shown as is).
    expect(flightYouLabel("Try it")).toBe(STATE_WORDS.your_step.label + ": Try it");
    expect(flightYouLabel("")).toBe(STATE_WORDS.your_step.label);
    expect(REASON_LABEL.flight_halted).toBe(STATE_WORDS.halted.label);
    expect(STATE_LABEL.offline).toBe(STATE_WORDS.offline.label);
    expect(STATE_LABEL.working).toBe(STATE_WORDS.working.label);
    expect(STATE_LABEL.idle).toBe(STATE_WORDS.idle.label);
  });

  it("tells a permission from a question by the dialog, as the phone does", () => {
    expect(askWordKey({ asking: { kind: "dialog" } })).toBe("permission");
    expect(askWordKey({ asking: { kind: "question" } })).toBe("question");
    // A dialog of choices to pick from is a question, whatever the CLI drew it in.
    expect(askWordKey({ asking: { kind: "dialog", select: true } })).toBe("question");
    expect(askWordKey({ asking: null })).toBe("question");
    expect(askWordKey(null)).toBe("question");
  });

  it("folds sessionState's finer tones into four", () => {
    expect(toneOf("attention")).toBe("attention");
    expect(toneOf("broken")).toBe("failed");
    expect(toneOf("working")).toBe("working");
    expect(toneOf("verifying")).toBe("working");
    for (const t of ["muted", "neutral", "waiting", "verified", "writing", undefined] as const) expect(toneOf(t)).toBe("quiet");
  });

  it("keeps a rarer state's own words, in its folded tone", () => {
    expect(chipOf({ state: "needs_you", reason: "setup_failed", label: "Setup failed", tone: "attention" })).toEqual({
      key: null,
      label: "Setup failed",
      tone: "attention",
    });
    expect(chipOf({ state: "limit", label: "Waiting on limit", tone: "waiting" })).toMatchObject({ key: null, tone: "quiet" });
    expect(chipOf({ state: "idle", label: "Stopped by you", tone: "neutral", end: "stopped" })).toMatchObject({ key: null });
  });
});

describe("the tones in CSS", () => {
  const tones = css("styles/tones.css");

  it("one class per tone, and the need-you count's attention fill", () => {
    for (const t of ["attention", "failed", "working", "quiet"] as const) expect(tones).toContain("." + toneClass(t) + " {");
    // The count's own bright amber (tokens.css --tone-attention-count), not
    // the dark --tone-attention that read as mud by day (pass-2 M10).
    expect(tones).toMatch(new RegExp("\\." + NEED_YOU_COUNT_CLASS + " \\{[^}]*background: var\\(--tone-attention-count\\);[^}]*color: var\\(--tone-attention-count-ink\\);"));
    expect(tones).toContain("--tone-failed: var(--tone-broken);");
  });

  it("is loaded, last of the components", () => {
    const idx = css("styles/index.css");
    expect(idx).toContain('@import "./tones.css" layer(components);');
    expect(idx.indexOf("tones.css")).toBeGreaterThan(idx.lastIndexOf("layer(components); /* 350"));
  });

  it("the lower bar's Needs you tab wears the attention colour; the bell's alert badge does not", () => {
    // The upper bar has no counts since 1.0; the Needs you tab's state icon
    // turns the attention colour while anything needs you (LowerBar, T-019).
    expect(css("components/LowerBar.css")).toMatch(/\.lb-tab \.lb-attn \{[^}]*color: var\(--attn\);/);
    expect(css("components/TopBar.css")).not.toContain("tb-count");
    // The bell's "N need you" row: its state icon wears it (a ui/Menu row, T-024).
    expect(css("components/NotificationsBell.css")).toMatch(/\.notif-waiting \.mf-mrow-ic \{[^}]*color: var\(--tone-attention\);/);
  });
});

describe("the bell's feed says the same word as the chip", () => {
  it("Permission for a dialog, Question for words or before the row is known — the chip's word", async () => {
    const { queryClient } = await import("../state/queries");
    const { notifFromEvent } = await import("../components/NotificationsBell");
    queryClient.setQueryData(["instances"], [
      { title: "dlg", activity: "clarify", asking: { kind: "dialog" } },
      { title: "words", activity: "clarify", asking: { kind: "question" } },
    ]);
    const ev = (session: string) => ({ event: "session.activity_changed", session, new: "clarify", ts: 1, data: {} }) as never;
    expect(notifFromEvent(ev("dlg"))?.text).toBe("Asks permission");
    expect(notifFromEvent(ev("words"))?.text).toBe("Question");
    expect(notifFromEvent(ev("unknown"))?.text).toBe("Question");
    const { desktopNoteFor } = await import("../lib/desktopNotify");
    expect(desktopNoteFor("session.activity_changed", {}, { session: "dlg", new: "clarify" })?.title).toMatch(/ asks permission$/);
    expect(desktopNoteFor("session.activity_changed", {}, { session: "words", new: "clarify" })?.title).toMatch(/needs you: Question$/);
    queryClient.setQueryData(["instances"], []);
  });
});

describe("a sub-line never repeats the chip's state (withoutChipWords)", () => {
  const working = chipSaidWords({ state: "working", label: "Working", tone: "working" }, "Working");
  const idle = chipSaidWords({ state: "idle", label: "Awaiting task", tone: "neutral" }, "Awaiting task");
  const asks = chipSaidWords({ state: "needs_you", reason: "question", label: "Question", tone: "attention" }, "Question");

  it("same state → only the age", () => {
    expect(withoutChipWords("working · 32m", working)).toBe("32m");
    expect(withoutChipWords("→ PR · working 12m", working)).toBe("→ PR · 12m");
    expect(withoutChipWords("↳ api · working · 6m", working)).toBe("↳ api · 6m");
    const held = chipSaidWords({ state: "starting", label: "Waiting for memory", tone: "muted", waiting: true }, "Waiting for memory");
    expect(withoutChipWords("New worker · waiting 3m · 2nd in line", held)).toBe("New worker · 3m · 2nd in line");
  });

  it("a detail the chip doesn't say is kept", () => {
    expect(withoutChipWords("idle — no report", idle)).toBe("no report");
    expect(withoutChipWords("✓ reported", working)).toBe("✓ reported");
    expect(withoutChipWords("✗ blocked", idle)).toBe("✗ blocked");
    // Different state words from the chip's stay whole.
    expect(withoutChipWords("working · 32m", idle)).toBe("working · 32m");
    const held = chipSaidWords({ state: "starting", label: "Waiting", tone: "muted" }, "Waiting");
    expect(withoutChipWords("waiting · 2 workers before it", held)).toBe("2 workers before it");
  });

  it("nothing left → empty, so the row draws no sub-line", () => {
    expect(withoutChipWords("? needs you · question", asks)).toBe("");
    expect(withoutChipWords("working", working)).toBe("");
    const lim = chipSaidWords({ state: "limit", label: "Waiting on limit", tone: "waiting" }, "Waiting on limit");
    expect(withoutChipWords("usage limit — waiting", lim)).toBe("");
  });

  it("a chip naming a git stage or a group step says only its own words", () => {
    const pr = chipSaidWords({ state: "idle", label: "Awaiting task", tone: "neutral" }, "PR open", false);
    expect(withoutChipWords("→ PR · idle", pr)).toBe("→ PR · idle");
  });
});
