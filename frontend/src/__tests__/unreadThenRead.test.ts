/** F2 (the live run): after a server restart a permission was first drawn
 * unread ("could not turn this one into buttons", its terminal live, no
 * answer on the card); once read, the deck held it under "This changed: see
 * the new one", because only a loading card counted as the same ask read
 * later. An unread card takes no answer, so its reading is no change under
 * anyone's hand: the read card shows in its place, with no sign. */

import { describe, expect, it } from "vitest";
import { changedUnder, NOTHING_SHOWN, nextShowing, sameAsk } from "../lib/deckHold";
import { code, squash } from "./sourceText";

const unread = { key: "card:c-raw", title: "api", kind: "ask", want: "It asks you something on its screen", unread: true };
const read = { key: "ask:api#4", title: "api", kind: "permission", want: "Wants to run a command: touch a.txt" };

describe("an unread prompt, read a moment later", () => {
  it("is the same ask", () => {
    expect(sameAsk(unread, read)).toBe(true);
  });
  it("the deck shows it in place: no change sign, the clock not restarted", () => {
    const s = nextShowing(NOTHING_SHOWN, unread, { now: 1000 });
    expect(nextShowing(s, read, { now: 1400 })).toMatchObject({ at: 1000, changed: false });
    expect(changedUnder(unread, [read], () => false)).toBeNull();
  });
  it("another session's card is still another ask", () => {
    expect(sameAsk(unread, { ...read, title: "web" })).toBe(false);
  });
  it("a read card that became another question still is one", () => {
    expect(sameAsk(read, { ...read, key: "ask:api#5", want: "Wants to run a command: rm -rf build" })).toBe(false);
  });
});

describe("every place that answers passes it on", () => {
  it("the deck's held card", () => {
    expect(code("components/decisions/DecisionsView.tsx")).toMatch(/loading: !!card\.loading, unread: !!card\.unread, exact:/);
  });
  it("a tile's card", () => {
    expect(squash(code("components/grid/PaneDecision.tsx"))).toContain("loading: !!card.loading, unread: !!card.unread } : null, {");
  });
});
