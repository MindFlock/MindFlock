/** Choices go to the pop-up (T-036, SPEC §6.5).
 *
 * A choice card in the Needs you stack lists its answers (1–n pick on the
 * card) and one "Choose…" entry; Enter is that entry. It opens today's ask
 * pop-up OVER the stack — the one exception to "the pop-up never opens while
 * Needs you shows" (lib/ask `askSuppressed` "deck") — showing that ask alone
 * (the stack is the stepper: no "1 of N"). After the answer the pop-up
 * closes and the stack shows its next card; Later or Esc leaves the stack on
 * the same card. It never steps on to another session's ask. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { Dialog, Instance } from "../api/types";
import { code } from "./sourceText";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});
vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})), instApi: vi.fn(async () => ({})), ApiError: class extends Error {} }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { askSuppressed, openAskFromStack, stackAsk } = await import("../lib/ask");
const { askArm } = await import("../lib/askGuard");
const { useUi } = await import("../state/store");
const { decisionCards } = await import("../lib/decisions");
const { cardFace } = await import("../lib/cardFace");
const { DecisionCard, CHOOSE_PRESS } = await import("../components/decisions/DecisionCard");

const NOW = Math.floor(Date.now() / 1000);
const inst = (title: string, extra: Partial<Instance> = {}) =>
  ({ title, program: "claude", provider: "claude", status: "running", started: true, stage: "agent", activity: "clarify", activity_since: NOW - 120, diff_stat: null, workspace_missing: false, last_turn: null, ...extra }) as Instance;
const asks = (title: string) => inst(title, { asking: { kind: "dialog", text: null, ts: NOW, dialog_id: "d1", parsed: true, source: null } });
const THREE: Dialog = {
  id: "d1",
  parsed: true,
  kind: "select",
  question: "Which database should the search index use?",
  command: null,
  options: [
    { key: "1", label: "Postgres full-text", kind: "other" },
    { key: "2", label: "SQLite FTS5", kind: "other" },
    { key: "3", label: "A separate search service", kind: "other" },
  ],
} as Dialog;

describe("the rule it lifts: never over Needs you — except the ask the stack opened", () => {
  const item = (title: string) => ({ title, kind: "dialog" as const, text: "", ts: NOW, dialogId: "d1", key: "d:d1@1", parsed: true });
  const base = { popupOn: true, memory: { handled: () => false }, focused: null, typedAt: 0, otherDialog: false, deck: true };

  it("holds every other ask back while the stack shows", () => {
    expect(askSuppressed(item("orchestrator"), base)).toBe("deck");
    expect(askSuppressed(item("api"), { ...base, stackAsk: "orchestrator" })).toBe("deck");
  });

  it("lets the stack's own ask through; the other rules still hold", () => {
    expect(askSuppressed(item("orchestrator"), { ...base, stackAsk: "orchestrator" })).toBe("");
    expect(askSuppressed(item("orchestrator"), { ...base, stackAsk: "orchestrator", popupOn: false })).toBe("off");
    expect(askSuppressed(item("orchestrator"), { ...base, stackAsk: "orchestrator", otherDialog: true })).toBe("other-dialog");
  });
});

describe("openAskFromStack and the hand-back", () => {
  it("opens the pop-up on that session, armed, and remembers the card it came from", () => {
    askArm.set(false);
    openAskFromStack("orchestrator", "ask:orchestrator#4");
    expect(useUi.getState()).toMatchObject({ openDialog: "ask", dialogTarget: "orchestrator" });
    expect(askArm.get()).toBe(true);
    expect(stackAsk.get()).toEqual({ title: "orchestrator", card: "ask:orchestrator#4" });
    useUi.getState().closeDialog();
    stackAsk.end("orchestrator", "later");
  });

  it("tells the stack once how it ended, and only for its own session", () => {
    const heard: Array<[string, string]> = [];
    const off = stackAsk.onEnd((a, how) => heard.push([a.card, how]));
    openAskFromStack("orchestrator", "ask:orchestrator#4");
    stackAsk.end("api", "answered"); // another session: not the stack's pop-up
    expect(heard).toEqual([]);
    stackAsk.end("orchestrator", "answered");
    stackAsk.end("orchestrator", "answered"); // said once
    expect(heard).toEqual([["ask:orchestrator#4", "answered"]]);
    expect(stackAsk.get()).toBeNull();
    off();
    useUi.getState().closeDialog();
  });

  it("a plain door (empty title) opens nothing", () => {
    useUi.getState().closeDialog();
    openAskFromStack("", "k");
    expect(useUi.getState().openDialog).toBeNull();
    expect(stackAsk.get()).toBeNull();
  });
});

describe("the choice card", () => {
  const card = () => decisionCards({ instances: [asks("orchestrator")], dialogs: { orchestrator: THREE } })[0];

  it("while its session is up, the question is answered in the card itself — no window to open (1.35)", () => {
    const c = card();
    expect(c.kind).toBe("choice");
    const h = renderToStaticMarkup(createElement(DecisionCard, { card: c, face: cardFace(c), instances: [asks("orchestrator")], now: Date.now(), onPress: vi.fn(), onOpen: () => {} }));
    // The question block (QuestionBlock) reads the prompt and draws every
    // step and answer in place; Choose… and its window are gone.
    expect(h).toContain("Reading the question…");
    expect(h).not.toContain("dc-row-more");
    expect(h).not.toContain("Every answer, in its own window");
  });

  it("on another computer (no live terminal here), its answers are listed 1–3 with their words, the first filled", () => {
    const c = { ...card(), device: "mac-mini" };
    const h = renderToStaticMarkup(createElement(DecisionCard, { card: c, face: cardFace(c), instances: [asks("orchestrator")], now: Date.now(), onPress: vi.fn(), onOpen: () => {} }));
    expect(h).not.toContain("Reading the question…");
    expect(h).toMatch(/class="dc-row dc-row-first"[^>]*data-key="1"><kbd>1<\/kbd>/);
    expect(h).toMatch(/data-key="2"><kbd>2<\/kbd>[\s\S]*SQLite FTS5/);
    expect(h).toMatch(/data-key="3"><kbd>3<\/kbd>/);
  });

  it("Choose… opens the pop-up (its press is the popup run)", () => {
    expect(CHOOSE_PRESS).toMatchObject({ label: "Choose…", run: { do: "popup" } });
  });
});

describe("wired in the stack and the pop-up", () => {
  const view = code("components/decisions/DecisionsView.tsx");
  const dlg = code("components/dialogs/AskDialog.tsx");

  it("Enter on a choice card is Choose… while its prompt is up; 1–n still pick on the card", () => {
    expect(view).toMatch(/if \(face && !face\.yes && face\.rows\.length\) return press\(!top\.presence \|\| top\.presence === "up" \? CHOOSE_PRESS : face\.rows\[0\]\);/);
    expect(view).toMatch(/case "pick": \{[\s\S]*?const row = face\?\.rows\.find\(\(r\) => r\.key === c\.key\);/);
  });

  it("the stack opens the pop-up as its own, and an answer there decides the card and shows the next", () => {
    expect(view).toMatch(/case "popup":[\s\S]{0,200}openAskFromStack\(card\.title, card\.key\)/);
    expect(view).toMatch(/stackAsk\.onEnd\(\(a, how\) => \{\s*if \(how !== "answered"\) return;/);
    expect(view).toMatch(/setDone\(\(m\) => new Map\(m\)\.set\(a\.card, Date\.now\(\)\)\);/);
  });

  it("over the stack the pop-up shows that ask alone and closes after it — never on to another session", () => {
    // It never opens by itself any more (T-179), so the stack's own pop-up is
    // the only one that can be up over Needs you.
    expect(dlg).not.toContain("askArm.set(false)");
    expect(dlg).toMatch(/if \(overStackRef\.current\) \{\s*stackAsk\.end\(target, "answered"\);\s*useUi\.getState\(\)\.closeDialog\(\);\s*return;\s*\}\s*const next = nextAfter/);
    expect(dlg).toMatch(/if \(overStack\) \{\s*stackAsk\.end\(current\.title, how\);\s*useUi\.getState\(\)\.closeDialog\(\);\s*\}/);
    expect(dlg).toMatch(/count=\{overStack \|\| at < 0 \? 1 : queue\.length\}/);
    expect(dlg).toMatch(/onStep=\{\(delta\) => \{\s*if \(overStack\) return;/);
  });
});
