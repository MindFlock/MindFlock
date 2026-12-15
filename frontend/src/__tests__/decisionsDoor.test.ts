/**
 * A door to a session asking permission opens Decisions on THAT card, and it
 * stays on top. In the preview (scenario todo), focusing pdf-receipts or
 * mobile-push and pressing Needs you showed its card for a moment, then
 * billing-export's: the deck had saved the card's key, and a permission
 * card's key changes once its prompt is read (`ask:<title>@<since>` while
 * "Reading the prompt…", `ask:<title>@<dialog id>` after), so the saved key
 * matched nothing and the deck fell back to its first card.
 */
import { describe, expect, it } from "vitest";
import type { Dialog, Instance } from "../api/types";
import { cardFor, deckOrder, dialogCard, followStartKey } from "../lib/decisions";
import { code } from "./sourceText";

const NOW = 1_800_000_000;
const inst = (title: string) => ({ title, repo: "/src/acme-api", status: "running", started: true, activity: "idle" }) as unknown as Instance;
const ask = (id: string, command: string): Dialog => ({
  id,
  parsed: true,
  kind: "dialog",
  question: "Do you want to proceed?",
  command,
  options: [
    { key: "1", label: "Yes", kind: "yes" },
    { key: "2", label: "No (esc)", kind: "no" },
  ],
});

// billing-export's prompt is read first; mobile-push's a moment later.
const billing = dialogCard(inst("billing-export"), ask("d-b", "uv add redis"), NOW - 60);
const reading = dialogCard(inst("mobile-push"), undefined, NOW - 30);
const read = dialogCard(inst("mobile-push"), ask("d-m", "npm install firebase-admin"), NOW - 30);
const never = () => false;

describe("the door's card stays on top when its prompt is read", () => {
  it("the key really changes (why a saved key went stale)", () => {
    expect(reading.key).not.toBe(read.key);
    expect(reading.title).toBe(read.title);
  });

  it("follows the session's card to its new key", () => {
    const start = cardFor([billing, reading], "mobile-push")!;
    expect(deckOrder([billing, reading], [], new Set(), start.key)[0].title).toBe("mobile-push");
    const key = followStartKey([billing, read], { key: start.key, title: start.title }, never);
    expect(key).toBe(read.key);
    expect(deckOrder([billing, read], [], new Set(), key)[0].title).toBe("mobile-push");
    // Without following, the stale key starts nothing: billing-export on top.
    expect(deckOrder([billing, read], [], new Set(), start.key)[0].title).toBe("billing-export");
  });

  it("keeps a key that is still there, and lets go once the card was acted on", () => {
    expect(followStartKey([billing, read], { key: read.key, title: "mobile-push" }, never)).toBe(read.key);
    expect(followStartKey([billing, read], { key: reading.key, title: "mobile-push" }, (k) => k === reading.key)).toBe("");
    expect(followStartKey([billing], { key: reading.key, title: "mobile-push" }, never)).toBe("");
    expect(followStartKey([billing, read], null, never)).toBe("");
  });

  it("the deck uses it, in its order and as cards change", () => {
    const view = code("components/decisions/DecisionsView.tsx");
    expect(view).toContain("startCard.current = { key: hit.key, title: hit.title };");
    expect(view.match(/followStartKey\(cards, s,/g)?.length).toBe(2);
  });
});
