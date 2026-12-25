/** The note form (components/decisions/NoteForm.tsx, T-032; SPEC §6.3):
 *
 * - N on a card to check opens it: "What's wrong? csv-export reads this,
 *   fixes it, and the card comes back.", the box, Send back;
 * - Send back stays greyed until there are words, and a few are enough
 *   ("I don't like it, try again");
 * - Enter sends, Shift+Enter is a new line, Esc cancels;
 * - "Also sent:" chips name the failed claims and failed steps that go along
 *   by themselves (only where the review store's Send back adds them);
 * - MindFlock's own questions never open it: their No is one click. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { Instance, OutboxWaiting } from "../api/types";
import type { ReviewCard } from "../components/todo/review/types";
import { code } from "./sourceText";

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
const { DecisionCard, cardKeyAct } = await import("../components/decisions/DecisionCard");
const { NoteForm, noteKeyAct, alsoSentOf, NOTE_PLACEHOLDER, NOTE_EMPTY_TIP } = await import("../components/decisions/NoteForm");

const NOW = Math.floor(Date.now() / 1000);
const inst = (title: string, extra: Partial<Instance> = {}) =>
  ({ title, program: "claude", provider: "claude", status: "running", started: true, stage: "agent", activity: "idle", activity_since: NOW - 360, diff_stat: null, workspace_missing: false, last_turn: null, ...extra }) as Instance;
const review = (fail: boolean, stepResult: "works" | "doesnt" | null = null): ReviewCard =>
  ({
    id: "c-csv",
    session: "csv-export",
    title: "Invoices can now be downloaded as a CSV file",
    branch: "feat/csv-export",
    base: "main",
    ahead: 1,
    diff: { files: 2, added: 48, removed: 3 },
    pr: null,
    finished_at: NOW - 360,
    claims: [
      { text: "Export writes every invoice", evidence: { result: "pass" } },
      { text: "Amounts keep two decimals", evidence: { result: fail ? "fail" : "pass" } },
    ],
    steps: [{ text: "Invoices → Export CSV.", expect: "Do the amounts keep two decimals?", result: stepResult }],
    verdict: { state: "open" },
    check: null,
  }) as unknown as ReviewCard;
const csvCard = (fail = true, step: "works" | "doesnt" | null = null) =>
  decisionCards({ instances: [inst("csv-export", { autopilot: { depth: "pr" } as unknown as Instance["autopilot"] })], reviews: [review(fail, step)] }).find((c) => c.kind === "ready_to_check")!;

type FormProps = Parameters<typeof NoteForm>[0];
const form = (extra: Partial<FormProps> = {}) =>
  renderToStaticMarkup(createElement(NoteForm, { id: "box", ask: "What's wrong?", send: "Send back", text: "", onText: () => {}, onSend: () => {}, onCancel: () => {}, ...extra }));
const submit = (h: string) => h.match(/<button type="submit"[^>]*>/)?.[0] || "";

describe("the note form", () => {
  it("keeps Send back greyed until there are words, and a few are enough", () => {
    expect(submit(form())).toMatch(/disabled=""/);
    expect(submit(form())).toContain('title="' + NOTE_EMPTY_TIP + '"');
    expect(submit(form({ text: "   \n " }))).toMatch(/disabled=""/);
    expect(submit(form({ text: "I don't like it, try again" }))).not.toMatch(/disabled/);
    expect(form()).toMatch(/<button type="submit"[^>]*>.*Send back<\/button>/);
  });

  it("says what to write, and that a short note will do", () => {
    const h = form({ ask: "What's wrong? csv-export reads this, fixes it, and the card comes back." });
    expect(h).toContain('<label class="dc-note-ask" for="box">What&#x27;s wrong? csv-export reads this, fixes it, and the card comes back.</label>');
    expect(h).toContain('placeholder="' + NOTE_PLACEHOLDER.replace(/'/g, "&#x27;") + '"');
    expect(NOTE_PLACEHOLDER).toBe("e.g. “I don't like it, try again” is enough");
    expect(h).toContain("Enter sends · Shift+Enter new line · Esc cancels");
    expect(form({ compact: true })).toContain("Enter sends · Esc cancels");
  });

  it("Enter sends, Shift+Enter is a new line, Esc cancels; typing a letter does neither", () => {
    expect(noteKeyAct({ key: "Enter" })).toBe("send");
    expect(noteKeyAct({ key: "Enter", shiftKey: true })).toBeNull();
    expect(noteKeyAct({ key: "Enter", isComposing: true })).toBeNull();
    expect(noteKeyAct({ key: "Escape" })).toBe("cancel");
    expect(noteKeyAct({ key: "n" })).toBeNull();
    expect(noteKeyAct({ key: "y" })).toBeNull();
  });

  it("never sends empty words, whatever the key (the send goes through one guard)", () => {
    const src = code("components/decisions/NoteForm.tsx");
    expect(src).toMatch(/const send = \(\) => \{\s*if \(ready\) p\.onSend\(\);\s*\};/);
    expect(src).toMatch(/else send\(\);/);
    expect(src).toMatch(/onSubmit=\{\(e\) => \{\s*e\.preventDefault\(\);\s*send\(\);/);
  });

  it("takes the focus when it opens", () => {
    expect(code("components/decisions/NoteForm.tsx")).toMatch(/useEffect\(\(\) => \{\s*ref\.current\?\.focus\(\);\s*\}, \[\]\);/);
  });
});

describe("Also sent", () => {
  it("names the failed claims and failed steps a Send back carries by itself", () => {
    expect(alsoSentOf(csvCard(true))).toEqual(["Amounts keep two decimals"]);
    expect(alsoSentOf(csvCard(true, "doesnt"))).toEqual(["Amounts keep two decimals", "Invoices → Export CSV."]);
    expect(alsoSentOf(csvCard(false, "works"))).toEqual([]);
  });

  it("shows them as chips under the box, and nothing when there are none", () => {
    const h = form({ alsoSent: ["Amounts keep two decimals"] });
    expect(h).toMatch(/<div class="dc-note-also"><span class="dc-note-also-label">Also sent:<\/span><span class="ui-chip is-outline" title="Amounts keep two decimals">/);
    expect(form()).not.toContain("Also sent");
  });

  it("only a card whose No goes through the review store's Send back has any", () => {
    const stop = decisionCards({
      instances: [
        inst("api", {
          flight: { id: "f-api", plan_name: "Ship it", cursor: 0, total: 2, state: "halted", step: { id: "s1", kind: "command", title: "Run the tests", state: "failed", actor: "agent" } } as unknown as Instance["flight"],
        }),
      ],
    }).find((c) => c.kind === "halted")!;
    expect(alsoSentOf(stop)).toEqual([]);
  });
});

describe("on the card", () => {
  it("N on a card to check opens the note (it sends nothing by itself)", () => {
    const card = csvCard();
    const face = cardFace(card);
    const a = cardKeyAct({ key: "n" }, card, face);
    expect(a).toEqual({ act: "press", button: face.no });
    expect(face.no?.note).toMatchObject({ ask: "What's wrong? csv-export reads this, fixes it, and the card comes back.", send: "Send back" });
  });

  it("the note form takes the buttons' place, with Send back and the failed claim as a chip", () => {
    const card = csvCard();
    const face = cardFace(card);
    for (const size of ["full", "compact"] as const) {
      const h = renderToStaticMarkup(createElement(DecisionCard, { card, face, size, now: Date.now(), steering: true, note: face.no, steerText: "", onPress: () => {} }));
      expect(h).toContain("dc-note");
      expect(h).toMatch(/<button type="submit"[^>]*disabled=""[^>]*>.*Send back<\/button>/);
      expect(h).toContain("Also sent:");
      expect(h).toContain(">Amounts keep two decimals<");
      // The two answers are gone while the note is open.
      expect(h).not.toMatch(/\b(dc-yes|dcc-yes|dc-no|dcc-no)\b/);
    }
  });

  it("MindFlock's own No (leave a failed scheduled run) never opens the note: one click", () => {
    const sched = {
      key: "unattended::missed:plan:p1",
      title: "",
      kind: "unattended",
      reason: "Didn't start at Mon 09:00",
      since: NOW,
      text: "Scheduled run of “Nightly” didn't start",
      actions: ["run_now", "dismiss"],
      unattended: { key: "missed:plan:p1", name: "Nightly", by: "schedule", device: "", reason: { code: "device_offline", text: "Didn't start", fix: "", step: "" }, action: { kind: "run_plan", plan_id: "p1" } },
    } as unknown as OutboxWaiting;
    const card = decisionCards({ instances: [], waiting: [sched] }).find((c) => c.kind === "unattended")!;
    const face = cardFace(card);
    expect(face.no?.label).toBe("Leave it");
    expect(face.no?.note).toBeUndefined();
    expect(cardKeyAct({ key: "n" }, card, face)).toEqual({ act: "press", button: face.no });
  });
});
