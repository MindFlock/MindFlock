/** Four lines the newcomer (judge 3) read twice, said plainly on every
 * surface:
 *  1. "Look at:" — a command says "It wants to run:", a file "The file:",
 *     anything else no label (its text says what it is).
 *  2. "Paused before “Push”, your halt point" — "…: you asked it to stop there".
 *  3. "claim only" — "the agent says so; not checked".
 *  4. "How far it goes: … · acme-web's rule" — "Yes goes as far as: … · set
 *     for acme-web". */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { Instance } from "../api/types";
import { code } from "./sourceText";
import parity from "../words/parity.fixture.json";

const STORE = new Map<string, string>();
(globalThis as { localStorage?: unknown }).localStorage = {
  getItem: (k: string) => (STORE.has(k) ? STORE.get(k)! : null),
  setItem: (k: string, v: string) => void STORE.set(k, String(v)),
  removeItem: (k: string) => void STORE.delete(k),
  clear: () => STORE.clear(),
};

const { decisionCards, dialogFile } = await import("../lib/decisions");
const { cardFace, lookLabel, lookLine } = await import("../lib/cardFace");
const { DecisionCard } = await import("../components/decisions/DecisionCard");
const { FAR_LEAD } = await import("../components/decisions/FarChip");
const { NO_PROOF } = await import("../components/todo/review/CheckCardDetail");

const NOW = Math.floor(Date.now() / 1000);
const asks = {
  title: "limits",
  program: "claude",
  provider: "claude",
  status: "running",
  started: true,
  stage: "agent",
  activity: "clarify",
  activity_since: NOW - 60,
  diff_stat: null,
  workspace_missing: false,
  last_turn: null,
  asking: { kind: "dialog", text: null, ts: NOW, dialog_id: "d1", parsed: true, source: null },
} as unknown as Instance;
const prompt = (over: Record<string, unknown>) => ({
  id: "d1",
  parsed: true,
  kind: "dialog" as const,
  question: "Do you want to make this edit to limits.py?",
  command: null,
  options: [
    { key: "1", label: "Yes", kind: "yes" as const },
    { key: "2", label: "No", kind: "no" as const },
  ],
  ...over,
});
const drawn = (dialog: ReturnType<typeof prompt>) => {
  const card = decisionCards({ instances: [asks], dialogs: { limits: dialog } }).find((c) => c.kind === "permission")!;
  const face = cardFace(card);
  return { face, html: renderToStaticMarkup(createElement(DecisionCard, { card, face, onPress: () => {} })) };
};

describe("1. a look-at line says what it is", () => {
  it("a command: It wants to run:", () => {
    const { face, html } = drawn(prompt({ heading: "Bash command", command: "uv add redis", question: "Do you want to proceed?" }));
    expect(face.lookAt).toMatchObject({ text: "uv add redis", code: true });
    expect(html).toContain('<span class="dc-look-label">It wants to run:</span>');
    expect(html).not.toContain("Look at:");
  });
  it("a file: The file:", () => {
    const { face, html } = drawn(prompt({ heading: "Edit file", detail: "services/search/limits.py" }));
    expect(face.lookAt).toMatchObject({ text: "services/search/limits.py", file: true });
    expect(html).toContain('<span class="dc-look-label">The file:</span><span class="dc-look-text">services/search/limits.py</span>');
  });
  it("a file prompt's path only: never for a command, never without a file heading", () => {
    expect(dialogFile({ heading: "Create file", command: null, detail: "a.txt" })).toBe("a.txt");
    expect(dialogFile({ heading: "Bash command", command: "ls", detail: "List files" })).toBeUndefined();
    expect(dialogFile({ heading: "Accessing workspace:", command: null, detail: "/Users/me/app" })).toBeUndefined();
    expect(dialogFile({ heading: "Edit file", command: null, detail: "  " })).toBeUndefined();
  });
  it("anything else: no label", () => {
    expect(lookLabel({ code: false })).toBe("");
    expect(lookLine({ text: "Amounts keep two decimals" })).toBe("Amounts keep two decimals");
    expect(lookLine({ text: "npm test", kind: "command" })).toBe("It wants to run: npm test");
    expect(lookLine({ text: "a.py", kind: "file" })).toBe("The file: a.py");
    expect(lookLine(null)).toBe("");
  });
  it("no surface says Look at:", () => {
    for (const f of ["components/decisions/DecisionCard.tsx", "components/decisions/CornerCard.tsx"]) expect(code(f)).not.toContain("Look at:");
  });
});

describe("2. a halt point says who put it there", () => {
  it("the parity card", () => {
    const c = (parity as { cards: Array<{ kind: string; headline: string; short: string }> }).cards.find((x) => x.kind === "paused")!;
    expect(c.headline).toBe("Paused before “Push”: you asked it to stop there");
    expect(c.short).toBe("Paused before “Push”");
    expect(JSON.stringify(parity)).not.toContain("your halt point");
  });
});

describe("3. a claim with no proof", () => {
  it("says so plainly", () => {
    expect(NO_PROOF).toBe("the agent says so; not checked");
  });
});

describe("4. how far Yes goes", () => {
  it("the line's lead", () => {
    // "Yes goes as far as:" was read twice by newcomer judge 5, "Yes also
    // does:" by judge 7.
    expect(FAR_LEAD).toBe("After Yes:");
    expect(code("components/decisions/FarChip.tsx")).not.toMatch(/"How far it goes/);
  });
});
