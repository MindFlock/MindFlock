/** Home (components/home), step 2: its row in the session list and its pane
 * over the server's entries (HOME-API.md v1). The pane draws what the server
 * says: a held leg only when the server held it, every place with its
 * computer, every typed word whole; 300 entries draw in well under 200 ms. */

import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { HomeView, SHOWN_STEP } from "../components/home/HomePane";
import { legPlace, legRowTitle, legWell, sessionChip, fromWords, wellWords } from "../components/home/HomeThread";
import { applyLive, homeRowLine, mergeEntries, needsWords, placeWords, type HomeEntry, type HomeLeg, type HomePage } from "../components/home/homeApi";
import { stateWord } from "../words";
import { cheapestMs } from "./cpuTime";
import { code, css, stripComments } from "./sourceText";

const NOW = 1798572500;

function leg(id: string, over: Partial<HomeLeg> = {}): HomeLeg {
  return {
    id,
    text: "",
    kind: "session",
    session: "invoice-pdf",
    computer: "rig",
    this_computer: false,
    state: "sent",
    session_state: "working",
    line: null,
    why: null,
    undo: { can: false, words: "It reached the session." },
    ...over,
  };
}

function entry(id: string, over: Partial<HomeEntry> = {}): HomeEntry {
  return {
    id,
    at: NOW - 600,
    from: { computer: "laptop", this_computer: true, via: "home" },
    text: "make the invoice PDF print the tax per country",
    mode: "auto",
    legs: [leg(id + "-l")],
    reply: null,
    kept: null,
    state: "working",
    ...over,
  };
}

const HOST: HomePage["host"] = {
  computer: "mac-mini",
  this_computer: false,
  epoch: 3,
  on: true,
  computers: [
    { name: "laptop", this_computer: true, on: true, version: "1.0.0", can_host: true },
    { name: "rig", this_computer: false, on: true, version: "0.24.2", can_host: false },
  ],
};
const AGENT: HomePage["agent"] = { state: "asleep", line: "Home's agent is asleep", enabled: true };

function page(entries: HomeEntry[], over: Partial<HomePage> = {}): HomePage {
  return { entries, more: false, host: HOST, agent: AGENT, ...over };
}

const draw = (p: HomePage) => renderToStaticMarkup(createElement(HomeView, { page: p }));
/** Text as the markup carries it (React writes ' as &#x27;). */
const esc = (t: string) => t.replace(/&/g, "&amp;").replace(/'/g, "&#x27;");

const LONG =
  "The tax rate the customer paid at checkout is stored on the order, but the invoice is rendered from the account's current country, and 41 accounts moved country after paying. Which rate should the PDF print for those?";

describe("the contract's helpers", () => {
  it("merges entries by id, in time order, and never drops one", () => {
    const a = entry("a", { at: 1 });
    const b = entry("b", { at: 3 });
    const merged = mergeEntries([a, b], [entry("c", { at: 2 }), { ...a, text: "changed" }]);
    expect(merged.map((e) => e.id)).toEqual(["a", "c", "b"]);
    expect(merged[0].text).toBe("changed");
  });

  it("applies the live messages: entry, gone, host, agent", () => {
    let p = page([entry("a")]);
    p = applyLive(p, { type: "entry", entry: entry("b", { at: NOW }) });
    expect(p.entries.map((e) => e.id)).toEqual(["a", "b"]);
    p = applyLive(p, { type: "gone", ids: ["a"] });
    expect(p.entries.map((e) => e.id)).toEqual(["b"]);
    p = applyLive(p, { type: "host", host: { ...HOST, on: false } });
    expect(p.host.on).toBe(false);
    p = applyLive(p, { type: "agent", agent: { ...AGENT, state: "working" } });
    expect(p.agent.state).toBe("working");
  });

  it("says the row's line in plain words", () => {
    const es = [entry("a", { state: "needs_you" }), entry("b"), entry("c"), entry("d", { state: "done" })];
    // Home counts only its own parts, and says so (Needs you counts every
    // session, so its number may be larger).
    expect(homeRowLine(es)).toBe("1 of yours needs you · 2 working");
    expect(homeRowLine([entry("a", { state: "needs_you" }), entry("b", { state: "needs_you" })])).toBe("2 of yours need you");
    expect(needsWords(1, true)).toBe("1 of yours here needs you");
    expect(homeRowLine([])).toBe("");
  });

  it("names every place with its computer, and this one as (this one)", () => {
    expect(placeWords("login-limit", "laptop", true)).toBe("login-limit · laptop (this one)");
    expect(legPlace(leg("x"))).toBe("invoice-pdf · rig");
    expect(legPlace(leg("x", { kind: "new", session: null, computer: "laptop", this_computer: true }))).toBe(
      "A new session on laptop (this one)"
    );
    expect(legPlace(leg("x", { kind: "home", session: null }))).toBe("Home's agent");
  });

  it("opens another computer's session by its <computer>::<title> row", () => {
    expect(legRowTitle(leg("x"))).toBe("rig::invoice-pdf");
    expect(legRowTitle(leg("x", { this_computer: true, computer: "laptop" }))).toBe("invoice-pdf");
    expect(legRowTitle(leg("x", { session: null }))).toBe("");
  });

  it("wears the words table's chips", () => {
    expect(sessionChip("working")?.label).toBe(stateWord("working"));
    expect(sessionChip("asks")?.label).toBe(stateWord("asks"));
    expect(sessionChip("done")?.label).toBe(stateWord("review"));
    expect(sessionChip(null)).toBeNull();
  });

  it("says who typed it when it was not this computer's Home", () => {
    expect(fromWords(entry("a"))).toBe("");
    expect(fromWords(entry("a", { from: { computer: "laptop", this_computer: false, via: "phone" } }))).toBe("From the phone");
    expect(fromWords(entry("a", { from: { computer: "mac-mini", this_computer: false, via: "quick" } }))).toBe(
      "From mac-mini, in the top box"
    );
  });
});

describe("the pane", () => {
  it("draws every typed word and every line whole", () => {
    const html = draw(
      page([
        entry("a", { text: LONG }),
        entry("b", { legs: [leg("b1", { session_state: "asks", asking: { kind: "question", text: LONG } })], state: "needs_you" }),
      ])
    );
    expect(html.split(esc(LONG)).length - 1).toBe(2);
  });

  it("names a computer for every place it shows", () => {
    const html = draw(page([entry("a"), entry("b", { legs: [leg("b1", { session: "api-auth", computer: "laptop", this_computer: true })] })]));
    expect(html).toContain("invoice-pdf on rig");
    expect(html).toContain("api-auth on laptop");
    // A part that needs something keeps the full form.
    const held = draw(page([entry("c", { state: "failed", legs: [leg("c1", { state: "failed", error: "rig is off" })] })]));
    expect(held).toContain("invoice-pdf · rig");
  });

  it("a send that went well is two lines: the words, then where it is and its state", () => {
    const html = draw(page([entry("a")]));
    expect(html).toContain('class="home-entry is-compact"');
    expect(html).toContain('class="home-leg is-compact"');
    expect(html).toContain("invoice-pdf on rig");
    expect(html).toContain("· " + stateWord("working").toLowerCase());
    // Open and Move it… are there, shown on hover or focus.
    expect(html).toContain('class="home-leg-tools"');
    const c = css("components/home/home.css");
    expect(c).toMatch(/\.home-leg\.is-compact:focus-within \.home-leg-tools/);
    expect(c).toMatch(/@media \(hover: none\)/);
    // The part's words are the text again (tidied by the server): said once.
    const tidied = draw(page([entry("t", { text: "clean up the tests", legs: [leg("t1", { text: "Clean up the tests." })] })]));
    expect(tidied).not.toContain("Clean up the tests.");
    expect(tidied).toContain("clean up the tests");
    expect(legWell(leg("x"))).toBe(true);
    expect(legWell(leg("x", { state: "queued" }))).toBe(true);
    for (const bad of [{ state: "held" as const }, { state: "waiting" as const }, { state: "failed" as const }, { asking: { kind: "permission" } }, { kind: "home" as const }])
      expect(legWell(leg("x", bad as Partial<HomeLeg>))).toBe(false);
    expect(wellWords(leg("x", { state: "queued", session_state: null }))).toEqual({ where: "invoice-pdf on rig", state: "in its queue there" });
    // An entry that needs you, or a part that asks, keeps its full size.
    expect(draw(page([entry("n", { state: "needs_you", legs: [leg("n1", { asking: { kind: "permission" } })] })]))).not.toContain("is-compact");
  });

  it("says Not sure only for a leg the server held", () => {
    expect(draw(page([entry("a")]))).not.toContain("Not sure where this goes");
    const held = entry("h", {
      state: "needs_you",
      legs: [leg("h1", { state: "held", session: null, computer: null, why: "You named api-auth, but invoice-pdf uploads the PDFs", choices: [{ label: "invoice-pdf · rig", to: { kind: "session" } }] })],
    });
    const html = draw(page([held]));
    expect(html).toContain("Not sure where this goes");
    expect(html).toContain("invoice-pdf uploads the PDFs");
  });

  it("puts what needs you on ONE line, never a stack of rows", () => {
    const html = draw(page([entry("a", { state: "needs_you" }), entry("b", { state: "needs_you" }), entry("c")]));
    expect(html.match(/class="home-needs"/g)?.length).toBe(1);
    expect(html).toContain("2 of yours here need you");
    expect(draw(page([entry("c")]))).not.toContain("home-needs");
  });

  it("opens on the first day with what Home is", () => {
    expect(draw(page([]))).toContain("Say what you want done");
  });

  it("shows the last copy with the banner when Home's computer is off, and what was sent since after it", () => {
    const html = draw(page([entry("a"), entry("k", { kept: "waiting", text: "and use the same font" })], { host: { ...HOST, on: false, copy_at: NOW } }));
    expect(html).toContain("mac-mini is off.");
    expect(html.indexOf("mac-mini is off.")).toBeLessThan(html.indexOf("and use the same font"));
    expect(html).toContain(esc("Joins Home's thread when its computer is back"));
  });

  it("shows a computer older than 1.0 with its version", () => {
    const html = draw(page([entry("a")]));
    expect(html).toContain("Lives on mac-mini");
    expect(html).toMatch(/rig<span class="home-comp-ver">0\.24\.2<\/span>/);
  });

  it("pages back with Earlier when there is more", () => {
    expect(draw(page([entry("a")], { more: true }))).toContain("Earlier");
    expect(draw(page([entry("a")]))).not.toContain("Earlier");
  });

  it("shows Home's agent's table", () => {
    const html = draw(
      page([entry("r", { legs: [leg("r1", { kind: "home", session: null })], reply: { state: "done", text: "Three are merged.", rows: [["Session", "State"], ["web-copy", "merged"]] } })])
    );
    expect(html).toContain("Three are merged.");
    expect(html).toContain("<th>Session</th>");
  });

  it("opens on 300 entries in well under 200 ms: the newest drawn, Earlier for the rest", () => {
    const many = Array.from({ length: 300 }, (_, n) => entry("m" + n, { at: NOW - (300 - n) * 60, text: "thing " + n + ": make the export faster" }));
    draw(page(many.slice(0, 10))); // warm the renderer once
    const html = draw(page(many));
    expect(html.match(/class="home-entry/g)?.length).toBe(SHOWN_STEP);
    expect(html).toContain("thing 299:");
    expect(html).not.toContain("thing 0:");
    expect(html).toContain("Earlier");
    // The entries kept for Earlier must cost next to nothing, however fast
    // or busy the machine: 1,200 of them against the SHOWN_STEP drawn ones
    // alone, both measured here and now, each the best of five runs. About
    // 1x when only the newest are drawn; drawing them all is about 8x.
    const lots = Array.from({ length: 1200 }, (_, n) => entry("k" + n, { at: NOW - (1200 - n) * 60, text: "thing " + n }));
    draw(page(lots));
    const shown = cheapestMs(() => draw(page(lots.slice(-SHOWN_STEP))));
    const kept = cheapestMs(() => draw(page(lots)));
    expect(kept).toBeLessThan(2 * shown);
    expect(cheapestMs(() => draw(page(many)))).toBeLessThan(200);
  });
});

describe("where Home is wired", () => {
  it("is the session list's first row, above every computer", () => {
    const sb = code("components/sidebar/Sidebar.tsx");
    expect(sb.indexOf("<HomeRowSlot />")).toBeGreaterThan(0);
    expect(sb.indexOf("<HomeRowSlot />")).toBeLessThan(sb.indexOf('devKey="__self"'));
  });

  it("draws its pane and row from the lazy chunk, warmed when the app is idle", () => {
    expect(code("lazyPages.ts")).toContain('export { HomePane } from "./components/home/HomePane"');
    expect(code("lazyPages.ts")).toContain('export { HomeRow } from "./components/home/HomeRow"');
    expect(code("components/grid/SpecialPane.tsx")).toContain("usePagesChunk(true)");
    expect(code("components/home/HomeRowSlot.tsx")).toContain("usePagesChunk(want)");
    expect(code("lib/pagesChunk.ts")).toContain("requestIdleCallback");
    // Opening Home and where it was left are decided in app.js, at once.
    expect(code("components/home/HomeRowSlot.tsx")).toContain("useHomeKeep()");
  });

  it("opening the app lands on Home unless the address names a place (the owner's pick)", async () => {
    // "Home + what needs me" is the first screen; a session, a page or a deep
    // link in the address opens there instead, and a reload of one stays.
    const { namesPlace } = await import("../components/home/homeOpen");
    expect(namesPlace("")).toBe(false);
    expect(namesPlace("#")).toBe(false);
    expect(namesPlace("#home")).toBe(false);
    for (const at of ["#terminals", "#projects", "#needs-you/api-auth", "#routes/canvas/api-auth", "#settings/accounts", "#incoming"]) {
      expect(namesPlace(at)).toBe(true);
    }
    const keep = code("components/home/homeOpen.ts");
    // The address as the page opened with it: the app writes #terminals into
    // a bare one as soon as it mounts.
    expect(keep).toContain('const OPENED_AT = typeof location !== "undefined" ? location.hash : "";');
    // With its own history entry (#home): a reload is Home again, and Back
    // closes it rather than leaving MindFlock on a fresh tab.
    expect(keep).toContain("if (!namesPlace(OPENED_AT)) showHome(true);");
    // Asked for again while open (its row, a key): its field, ready to type.
    expect(keep).toContain('document.querySelector<HTMLTextAreaElement>("section.home-over .home-input")?.focus();');
    // Left for a place: the address says that place, so a reload stays there.
    expect(keep).toContain('location.pathname + location.search + (useUi.getState().view === "grid" ? "#terminals" : "")');
    expect(code("lib/surfaceHash.ts")).toContain('export const TERMINALS_HASH = "#terminals";');
    // Nothing is kept between visits any more.
    expect(keep).not.toContain('"mf.home.open"');
  });

  it("open large is a pane, not a dialog: shortcuts, the corner card and What moved stay", () => {
    const over = code("components/home/HomeOverView.tsx");
    expect(over).toContain('role="region"');
    expect(over).not.toContain('role="dialog"');
  });

  it("the row's place is kept from the first paint, so no session moves when it is drawn", () => {
    expect(code("components/home/HomeRowSlot.tsx")).toContain("<pages.HomeRow /> : <HomeRowWait />");
    expect(code("components/home/HomeRow.tsx")).toContain("isPending ? <HomeRowWait /> : null");
    expect(stripComments(css("components/sidebar/SidebarRow.css"))).toMatch(/\.home-row-wait,\s*\.inst\.home-row \{[^}]*\bheight: 44px/);
  });

  it("does not move or cut words a person reads", () => {
    const sheet = stripComments(css("components/home/home.css"));
    expect(sheet).not.toMatch(/animation|transition|@keyframes/);
    expect(sheet).not.toMatch(/font-size:\s*\d+px/);
    expect(sheet).not.toMatch(/line-clamp/);
    // The one ellipsis is the row's summary line.
    expect(sheet.match(/text-overflow/g)?.length).toBe(1);
    expect(sheet).toMatch(/\.home-row-line \{[^}]*text-overflow/);
  });
});
