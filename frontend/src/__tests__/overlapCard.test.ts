/** T-178: two sessions, one file. The server builds one card per project
 * (backend core/overlap); the web draws it from its copy in GET
 * /api/decisions, answers it through POST /api/decisions/{id}/{op}, puts the
 * other order as one line under the two buttons, marks both sessions' rows
 * and starts their check card's look-at line with "… changed the same file". */

import { describe, expect, it, vi } from "vitest";

vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {} });

const calls: Array<{ path: string; json?: unknown }> = [];
vi.mock("../api/client", async (orig) => {
  const real = await orig<typeof import("../api/client")>();
  return { ...real, api: vi.fn(async (path: string, opts?: { json?: unknown }) => (calls.push({ path, json: opts?.json }), { ok: true })) };
});

const { overlapCards, overlapsOf, overlapWords, withOverlap } = await import("../components/decisions/kinds/extra");
const { runExtraOp } = await import("../components/decisions/kinds/extraRun");
const { cardFace } = await import("../lib/cardFace");
const { parseList, refsOf, serverCardFor } = await import("../lib/oneList");
const { KIND_GLYPH } = await import("../components/decisions/DecisionIcons");
import type { ServerCard } from "../lib/oneList";
import type { DecisionCard } from "../lib/decisions";

const SERVER = {
  id: "overlap-0123456789ab",
  kind: "overlap",
  glyph: "merge",
  band: "to_check",
  session: null,
  subject: "acme-api",
  since: 1000,
  headline: "csv-export and billing-export both change src/billing/export_csv.py",
  short: "csv-export and billing-export both…",
  ref: "card:overlap-0123456789ab",
  look_at: { text: "Whichever is merged second has to be redone on top of the first" },
  yes: { label: "csv-export goes first", effect: "Nothing is merged now. billing-export is told to build on csv-export once that is merged", op: "yes" },
  no: { label: "Leave both", effect: "Off the list. Each Diff still says who else changed the file", op: "no" },
  alt: { label: "billing-export goes first", effect: "csv-export is told to build on billing-export once that is merged", op: "other_first" },
  overlap: { path: "src/billing/export_csv.py", paths: ["src/billing/export_csv.py"], sessions: ["csv-export", "billing-export"] },
} as unknown as ServerCard;

const OTHER = { id: "review-1", kind: "review", band: "to_check", session: { title: "x" }, subject: "x", since: 1, headline: "h", short: "s", ref: "session:x", glyph: "k-review" } as unknown as ServerCard;

describe("the overlap card", () => {
  it("is drawn from the server's card: the project in the head, its words, both answers", () => {
    const cards = overlapCards([OTHER, SERVER]);
    expect(cards).toHaveLength(1);
    const c = cards[0];
    expect(c.kind).toBe("overlap");
    expect(c.key).toBe("card:overlap-0123456789ab");
    expect(c.title).toBe("");
    expect(c.where?.repo).toBe("acme-api");
    expect(c.want).toBe("csv-export and billing-export both change src/billing/export_csv.py");
    // The list column's row opens this card: one ref, the server's.
    expect(refsOf(c)).toEqual(["card:overlap-0123456789ab"]);
    expect(serverCardFor(c, [OTHER, SERVER])?.id).toBe(SERVER.id);
    expect(KIND_GLYPH.overlap).toBe("merge");
  });

  it("has two one-click answers and the other order as one line under them", () => {
    const face = cardFace(overlapCards([SERVER])[0]);
    expect(face.yes?.label).toBe("csv-export goes first");
    expect(face.yes?.effect).toBe("Nothing is merged now. billing-export is told to build on csv-export once that is merged");
    expect(face.yes?.outward).toBeFalsy();
    expect(face.no?.label).toBe("Leave both");
    expect(face.no?.note).toBeUndefined();
    expect(face.alt?.label).toBe("billing-export goes first");
    expect(face.alt?.effect).toBe("csv-export is told to build on billing-export once that is merged");
    expect(face.lookAt?.text).toBe("Whichever is merged second has to be redone on top of the first");
  });

  it("answers through the server's card route", async () => {
    const c = overlapCards([SERVER])[0];
    const face = cardFace(c);
    calls.length = 0;
    for (const op of [c.approve.op, c.reject.op, face.alt?.run.do === "op" ? face.alt.run.op : null]) {
      if (op && op.op === "extra") await runExtraOp(c, op, "");
    }
    expect(calls.map((x) => x.path)).toEqual([
      "/api/decisions/overlap-0123456789ab/yes",
      "/api/decisions/overlap-0123456789ab/no",
      "/api/decisions/overlap-0123456789ab/other_first",
    ]);
  });

  it("leaves a card the deck already took off", () => {
    expect(overlapCards([SERVER], new Set(["card:overlap-0123456789ab"]))).toEqual([]);
    expect(overlapCards(null)).toEqual([]);
  });
});

describe("where the session can be shipped, the overlap is said", () => {
  it("names the others for each session's row, card or not", () => {
    // An older server: from its cards.
    const m = overlapsOf({ cards: [SERVER, OTHER] });
    expect(m.get("csv-export")).toEqual(["billing-export"]);
    expect(m.get("billing-export")).toEqual(["csv-export"]);
    expect(m.has("x")).toBe(false);
    expect(overlapWords(["billing-export"])).toBe("billing-export changed the same file");
    // The list's own overlaps: also after an order or "Leave both" took the card off.
    const live = overlapsOf({ cards: [OTHER], overlaps: [{ path: "a.py", sessions: ["csv-export", "billing-export", "pdf-export"] }] });
    expect(live.get("billing-export")).toEqual(["csv-export", "pdf-export"]);
    expect(overlapsOf(null).size).toBe(0);
    expect(parseList({ count: 0, groups: [], cards: [], overlaps: [{ path: "a.py", sessions: ["a", "b"] }, { path: 1 }] })?.overlaps).toEqual([{ path: "a.py", sessions: ["a", "b"] }]);
    expect(parseList({ count: 0, groups: [], cards: [] })).not.toHaveProperty("overlaps");
  });

  it("starts a check card's look-at line with it, and leaves other kinds alone", () => {
    const base = { headline: "h", lookAt: { text: "Open Invoices", code: false }, yes: null, no: null, quiet: [], rows: [], more: false, extras: [], tone: "done" as const };
    const check = { kind: "ready_to_check" } as Pick<DecisionCard, "kind">;
    expect(withOverlap(check, base, ["billing-export"]).lookAt?.text).toBe("billing-export changed the same file · Open Invoices");
    expect(withOverlap(check, { ...base, lookAt: null }, ["billing-export"]).lookAt?.text).toBe("billing-export changed the same file");
    expect(withOverlap(check, base, [])).toBe(base);
    expect(withOverlap({ kind: "permission" }, base, ["billing-export"])).toBe(base);
  });
});
