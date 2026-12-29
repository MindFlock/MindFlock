/** An asleep tile says "Wakes on your next message": it takes that message.
 *
 * Found using it for real (wave 1.35, use-it): typing into an asleep tile
 * and pressing Enter lost the words without a word, nothing woke; and after
 * Wake it now the keyboard fell to the tile's first button (Hide), so the
 * next Enter hid the tile. The cover now holds a message box (focus home of
 * the tile) whose Enter sends through POST /send, which wakes the agent and
 * queues the words; after either, the terminal takes the keyboard once it is
 * back, unless the person went somewhere else meanwhile. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const sent: Array<[string, string]> = [];
vi.mock("../lib/sendPrompt", () => ({
  sendPrompt: vi.fn(async (title: string, text: string) => {
    sent.push([title, text]);
    return text.trim() !== "";
  }),
}));
vi.mock("../lib/wake", () => ({ wakeSession: vi.fn(async () => true) }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

import { PaneStatusBody, sendToSleeper, setWakeDraft, wakeDraft, wakeNow } from "../components/grid/PaneStatus";
import { wakeSession } from "../lib/wake";
import { stillInTile, TILE_HOME, wakeFocusStep } from "../lib/wakeFocus";
import type { TileStatus } from "../lib/tileState";
import { code } from "./sourceText";

const asleep: TileStatus = {
  icon: "st-waiting",
  word: "Asleep",
  sentence: "Asleep. Wakes on your next message",
  tip: "",
  needsYou: false,
  body: "asleep",
};

beforeEach(() => {
  sent.length = 0;
});

describe("the asleep tile", () => {
  it("draws a message box, the tile's focus home, over Wake it now", () => {
    const html = renderToStaticMarkup(createElement(PaneStatusBody, { title: "count-py", status: asleep }));
    expect(html).toContain("Wakes on your next message");
    expect(html).toMatch(/<textarea[^>]*data-focus-home=""/);
    expect(html).toMatch(/<textarea[^>]*placeholder="Type a message: it wakes and reads it"/);
    expect(html).toMatch(/<textarea[^>]*aria-label="Message to count-py"/);
    expect(html).toContain("Wake it now");
  });

  it("a tile drawn anew (phone width) shows what was typed and not sent", () => {
    setWakeDraft("count-py", "shorten the docstring and add the tests");
    const html = renderToStaticMarkup(createElement(PaneStatusBody, { title: "count-py", status: asleep }));
    expect(html).toContain(">shorten the docstring and add the tests</textarea>");
    setWakeDraft("count-py", "");
    expect(wakeDraft("count-py")).toBe("");
  });

  it("a moving tile has no box: nothing there to read a message", () => {
    const html = renderToStaticMarkup(
      createElement(PaneStatusBody, { title: "count-py", status: { ...asleep, body: "moving", sentence: "Moving to rig…" } })
    );
    expect(html).not.toContain("<textarea");
  });

  it("Enter sends the words to the session (POST /send wakes it and queues them)", async () => {
    expect(await sendToSleeper("count-py", "add a docstring")).toBe(true);
    expect(sent).toEqual([["count-py", "add a docstring"]]);
  });

  it("Wake it now still wakes it", async () => {
    expect(await wakeNow("count-py")).toBe(true);
    expect(wakeSession).toHaveBeenCalledWith("count-py");
  });
});

describe("the keyboard after a wake", () => {
  const at = { inTarget: false, stillHere: true, targetShown: false };

  it("waits for the terminal, then hands it the keyboard", () => {
    expect(wakeFocusStep(at)).toBe("retry");
    expect(wakeFocusStep({ ...at, targetShown: true })).toBe("focus");
    expect(wakeFocusStep({ ...at, inTarget: true })).toBe("done");
  });

  it("never takes it from someone who moved to another tile or a field", () => {
    expect(wakeFocusStep({ ...at, stillHere: false })).toBe("stop");
    expect(wakeFocusStep({ ...at, stillHere: false, targetShown: true })).toBe("stop");
  });

  it("still here: in the tile, or nowhere (the body, a control gone with the cover)", () => {
    const tile = { contains: (el: unknown) => el === inTile } as unknown as Element;
    const inTile = { isConnected: true } as unknown as Element;
    const elsewhere = { isConnected: true } as unknown as Element;
    const gone = { isConnected: false } as unknown as Element;
    const body = { isConnected: true } as unknown as Element;
    expect(stillInTile(inTile, tile, body)).toBe(true);
    expect(stillInTile(body, tile, body)).toBe(true);
    expect(stillInTile(gone, tile, body)).toBe(true);
    expect(stillInTile(null, tile, body)).toBe(true);
    expect(stillInTile(elsewhere, tile, body)).toBe(false);
  });

  it("a neighbour tile's focus home (where focusHome put it) is still ours", () => {
    const tile = { contains: () => false } as unknown as Element;
    const home = { isConnected: true, matches: (sel: string) => sel === TILE_HOME } as unknown as Element;
    const field = { isConnected: true, matches: () => false } as unknown as Element;
    expect(stillInTile(home, tile, null)).toBe(true);
    expect(stillInTile(field, tile, null)).toBe(false);
    expect(TILE_HOME).toContain(":not(input)");
  });
});

describe("the tile's focus home", () => {
  it("is the agent terminal's box, so a lost control never lands on Hide", () => {
    const src = code("components/grid/Pane.tsx");
    const at = src.indexOf('key="agent-term"');
    const div = src.slice(at, src.indexOf(">", at));
    expect(div).toContain('className={"pane-term agent-term"');
    expect(div).toContain('data-focus-home=""');
  });

  it("and the waking pane's body, while the agent starts", () => {
    const src = code("components/grid/Pane.tsx");
    expect(src).toContain('<div className="provisioning" data-focus-home="">');
  });
});
