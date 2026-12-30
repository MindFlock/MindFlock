/** A finished card in a folder another session shares (the live run, w152):
 * the server sends it with no Yes, since it refuses that commit, and a line
 * that says why. The page draws no Commit button, shows the line, and keeps
 * Not yet and Open session. */
import { describe, expect, it, vi } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import type { ServerCard } from "../lib/oneList";

vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {} });
vi.mock("../api/client", async (orig) => {
  const real = await orig<typeof import("../api/client")>();
  return { ...real, api: vi.fn(async () => ({ ok: true })) };
});

const { servedCard } = await import("../components/decisions/kinds/served");
const { cardFace } = await import("../lib/cardFace");
const { DecisionCard: DecisionCardFace } = await import("../components/decisions/DecisionCard");

const LINE = "MindFlock can't commit it by itself: invoice-pdf works in this same folder, and a commit here would hold both sessions' work.";

const shared: ServerCard = {
  id: "finished-1a2b3c4d5e6f",
  kind: "finished",
  glyph: "k-review",
  band: "to_check",
  ref: "session:billing-export",
  session: { title: "billing-export", agent: "claude", device: "" },
  subject: "billing-export",
  since: 1799997060,
  age_text: "5 min ago",
  headline: "Export invoices as CSV: 3 files changed, not committed yet",
  look_at: { text: LINE },
  folds: [],
  yes: null,
  no: { label: "Not yet…", effect: "The agent gets your why", op: "no", note_required: true },
  extras: [{ label: "Open session", op: "open" }],
  if_no_answer: { text: "Nothing happens, it waits." },
  short: "Finished, not committed",
} as unknown as ServerCard;

describe("finished work in a shared folder, on the page", () => {
  const card = servedCard(shared);
  const face = cardFace(card);
  const html = renderToStaticMarkup(createElement(DecisionCardFace, { card, face, instances: [], now: Date.now(), onPress: () => {}, onOpen: () => {} }));
  const shown = html.replace(/<[^>]+>/g, " ");

  it("has no Yes: nothing to press that the server would refuse", () => {
    expect(face.yes).toBeFalsy();
    expect(shown).not.toMatch(/Commit it|Commits its/);
  });

  it("says why, and keeps Not yet", () => {
    expect(shown.replace(/\s+/g, " ")).toContain(LINE.replace("can't", "can&#x27;t").replace("sessions'", "sessions&#x27;"));
    expect(face.no?.label).toBe("Not yet…");
    expect(shown).toContain("Not yet…");
  });
});
