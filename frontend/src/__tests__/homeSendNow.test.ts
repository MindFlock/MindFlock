/** A part waiting out its 5 s (router-seamless, the lead's real try, fault
 * E): its place and its reason at once, on one line with its buttons
 * ("→ heron-csv · why · goes in 5 s · Undo · Send now"); Send now sends it
 * through Home's server (POST /api/home/leg act "now", which calls Dispatch's
 * /api/dispatch/{batch}/{piece}/now on the computer that sent it); a held
 * part's Undo is "Take it back". */

import { beforeEach, describe, expect, it, vi } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const { api } = vi.hoisted(() => ({ api: vi.fn() }));
vi.mock("../api/client", () => ({ api, ApiError: class extends Error {} }));

const Acts = await import("../components/home/homeActs");
const { LegView } = await import("../components/home/HomeThread");

type HomeLeg = import("../components/home/homeApi").HomeLeg;
type HomeEntry = import("../components/home/homeApi").HomeEntry;

const NOW = 1798572500;
function leg(over: Partial<HomeLeg> = {}): HomeLeg {
  return {
    id: "l1",
    text: "",
    kind: "session",
    session: "heron-csv",
    computer: "laptop",
    this_computer: true,
    state: "waiting",
    batch: "b1",
    piece: "p1",
    goes_at: NOW + 5,
    why: "It changed the csv reader today",
    undo: { can: true, words: "Takes it back before it goes." },
    ...over,
  } as HomeLeg;
}
function entry(l: HomeLeg): HomeEntry {
  return { id: "h1", at: NOW, from: { computer: "laptop", this_computer: true, via: "home" }, text: "the export drops the last row", mode: "auto", legs: [l], state: "working" };
}
const draw = (el: unknown, props: Record<string, unknown>) =>
  renderToStaticMarkup(createElement(QueryClientProvider, { client: new QueryClient() }, createElement(el as never, props as never)));

beforeEach(() => {
  api.mockReset();
  vi.useFakeTimers();
  vi.setSystemTime(NOW * 1000);
});

describe("a part waiting its 5 s", () => {
  it("shows place, reason, time left and its buttons on one line, in that order", () => {
    const l = leg();
    const acts = draw(Acts.LegActs, { entry: entry(l), leg: l });
    const html = draw(LegView, { leg: l, acts: createElement("span", { dangerouslySetInnerHTML: { __html: acts } }) });
    const head = html.slice(html.indexOf('class="home-leg-head"'), html.indexOf("</div>", html.indexOf('class="home-leg-head"')));
    const at = (t: string) => head.indexOf(t);
    expect(at("→")).toBeGreaterThan(-1);
    expect(at("heron-csv")).toBeGreaterThan(at("→"));
    expect(at("· It changed the csv reader today")).toBeGreaterThan(at("heron-csv"));
    expect(at("· goes in 5 s")).toBeGreaterThan(at("· It changed the csv reader today"));
    expect(at(">Undo<")).toBeGreaterThan(at("· goes in 5 s"));
    expect(at(">Send now<")).toBeGreaterThan(at(">Undo<"));
    // Said once: no second reason line, no second row of buttons.
    expect(html.match(/It changed the csv reader today/g)).toHaveLength(1);
    expect(html).not.toContain('class="home-leg-acts"');
  });

  it("a part you named says so in the same place", () => {
    const l = leg({ named: true });
    expect(draw(LegView, { leg: l })).toContain("· You named it.");
  });

  it("Send now goes through Home's server as act now", async () => {
    api.mockResolvedValueOnce({ entry: entry(leg({ state: "sent" })) });
    await Acts.legAct("h1", "l1", { act: "now" });
    expect(api).toHaveBeenCalledWith("/api/home/leg", { method: "POST", json: { entry: "h1", leg: "l1", act: "now" } });
  });

  it("only a waiting part from Dispatch has Send now; a group's line waits its turn", () => {
    expect(Acts.sendsNow(leg())).toBe(true);
    expect(Acts.sendsNow(leg({ state: "sent" }))).toBe(false);
    expect(Acts.sendsNow(leg({ state: "held" }))).toBe(false);
    expect(Acts.sendsNow(leg({ batch: null }))).toBe(false);
    expect(Acts.sendsNow(leg({ run: "r1" }))).toBe(false);
    const sent = leg({ state: "sent", undo: { can: false, words: "" } });
    expect(draw(Acts.LegActs, { entry: entry(sent), leg: sent })).not.toContain("Send now");
  });

  it("once its wait is out: sending…, Undo only, no Send now (N5)", async () => {
    const { legMoving } = await import("../components/home/HomeThread");
    const gone = leg({ goes_at: NOW - 1 });
    expect(legMoving(gone, NOW * 1000)).toBe("sending…");
    expect(legMoving(leg(), NOW * 1000)).toBe("goes in 5 s");
    const clock = vi.spyOn(Date, "now").mockReturnValue(NOW * 1000);
    try {
      const html = draw(Acts.LegActs, { entry: entry(gone), leg: gone });
      expect(html).toContain(">Undo<");
      expect(html).not.toContain("Send now");
      expect(draw(Acts.LegActs, { entry: entry(leg()), leg: leg() })).toContain("Send now");
    } finally {
      clock.mockRestore();
    }
  });

  it("a held part's Undo is Take it back", () => {
    const held = leg({ state: "held", choices: [{ label: "heron-csv · laptop", to: { kind: "session", title: "heron-csv" } }] });
    const html = draw(Acts.LegActs, { entry: entry(held), leg: held });
    expect(html).toContain(">Take it back<");
    expect(html).not.toContain(">Undo<");
    expect(html).not.toContain("Send now");
  });
});
