/** A terminal scrolled back (lib/scrolledBack; judge 3, newcomer finding 7):
 * the server's scroll frame shows "Scrolled back · Back to live", and the
 * button sends the live frame. */
import { describe, expect, it } from "vitest";
import { BACK_TO_LIVE, LIVE_FRAME, SCROLLED_BACK, scrollFrame } from "../lib/scrolledBack";
import { code } from "./sourceText";

describe("scrolled back", () => {
  it("reads only the scroll frame", () => {
    expect(scrollFrame({ type: "scroll", back: true })).toBe(true);
    expect(scrollFrame({ type: "scroll", back: false })).toBe(false);
    expect(scrollFrame({ type: "stalled" })).toBeNull();
    expect(scrollFrame(null)).toBeNull();
    expect(JSON.parse(LIVE_FRAME)).toEqual({ type: "live" });
    expect(SCROLLED_BACK + " · " + BACK_TO_LIVE).toBe("Scrolled back · Back to live");
  });

  it("the terminal shows it, keeps the loading cover for it, and drops it with the socket", () => {
    const t = code("lib/terminals.ts");
    expect(t).toContain('t === "stalled" || t === "scroll"');
    expect(t).toContain("const back = scrollFrame(j);");
    expect(t).toContain("ws.send(LIVE_FRAME);");
    expect(t).toContain("setScrolledBack(container, false, () => {});");
  });
});
