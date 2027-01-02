/** Home, step 3: the field and the acts (HOME-API.md v1). One draft with the
 * top box; Enter sends with a request id and the send shows at once; one that
 * didn't go is one press from going again; Undo puts the words back; a held
 * part's two choices are buttons; Ask Home only while Home's agent is on; a
 * session's question answered here leaves Home at once (the answer log); the
 * confirm is a person's press only. */

import { beforeEach, describe, expect, it, vi } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const { api, ApiError } = vi.hoisted(() => {
  class ApiError extends Error {
    status: number;
    body: unknown;
    constructor(status: number, message: string, body: unknown) {
      super(message);
      this.status = status;
      this.body = body;
    }
  }
  return { api: vi.fn(), ApiError };
});
vi.mock("../api/client", () => ({ api, ApiError }));

const A = await import("../components/home/homeApi");
const Acts = await import("../components/home/homeActs");
const F = await import("../components/home/HomeField");
const { HOME_KEY } = await import("../components/home/useHome");
const { queryClient } = await import("../state/queries");
const { topBoxDraft } = await import("../lib/topBoxOpen");
const { code, codeFilesWith } = await import("./sourceText");

type HomeEntry = import("../components/home/homeApi").HomeEntry;
type HomeLeg = import("../components/home/homeApi").HomeLeg;

const NOW = 1798572500;
function leg(id: string, over: Partial<HomeLeg> = {}): HomeLeg {
  return { id, text: "", kind: "session", session: "invoice-pdf", computer: "rig", this_computer: false, state: "sent", ...over };
}
function entry(id: string, over: Partial<HomeEntry> = {}): HomeEntry {
  return { id, at: NOW, from: { computer: "laptop", this_computer: true, via: "home" }, text: "make the totals round", mode: "auto", legs: [leg("l1")], state: "working", ...over };
}
const flush = () => new Promise((r) => setTimeout(r, 0));
// eslint-disable-next-line @typescript-eslint/no-explicit-any
// The field's picture handling reads Shared files (a query): the app's own
// provider, as App gives it.
const draw = (el: (p: any) => unknown, props: Record<string, unknown> = {}) =>
  renderToStaticMarkup(createElement(QueryClientProvider, { client: new QueryClient() }, createElement(el as never, props as never)));

beforeEach(() => {
  api.mockReset();
  topBoxDraft.save("");
  queryClient.setQueryData(HOME_KEY, { entries: [], more: false, host: { computer: "mac-mini", this_computer: false, epoch: 1, on: true, computers: [] }, agent: { state: "asleep", line: "", enabled: true } });
});

describe("one draft with the top box", () => {
  it("shows the top box's words, and is told when they change", () => {
    topBoxDraft.save("check the export on rig");
    expect(draw(F.HomeField, { agent: { enabled: true } })).toContain("check the export on rig");
    const seen: string[] = [];
    const stop = topBoxDraft.subscribe(() => seen.push(topBoxDraft.read()));
    topBoxDraft.save("and the totals");
    topBoxDraft.save("and the totals"); // the same words: no news
    stop();
    topBoxDraft.save("after");
    expect(seen).toEqual(["and the totals"]);
  });

  it("puts Undo's words above newer words, never over them", () => {
    expect(A.withGivenBack("fix totals", "")).toBe("fix totals");
    expect(A.withGivenBack("fix totals", "and docs")).toBe("fix totals\nand docs");
    expect(A.withGivenBack("fix totals", "fix totals\nand docs")).toBe("fix totals\nand docs");
    topBoxDraft.save("newer words");
    Acts.giveBackToField("taken back");
    expect(topBoxDraft.read()).toBe("taken back\nnewer words");
  });
});

describe("the choices", () => {
  it("offers Ask Home only while Home's agent is on; with it off Home still sends", () => {
    expect(F.fieldModes({ enabled: true })).toEqual(["auto", "new", "ask"]);
    expect(F.fieldModes({ enabled: false })).toEqual(["auto", "new"]);
    const off = draw(F.HomeField, { agent: { enabled: false } });
    expect(off).not.toContain("Ask Home");
    expect(off).toContain("Best place");
    expect(off).toContain("Send");
    expect(draw(F.HomeField, { agent: { enabled: true } })).toContain("Ask Home");
  });
  it("says what to type for each", () => {
    expect(F.fieldPlaceholder("auto")).toBe("Say what you want done");
    expect(F.fieldPlaceholder("new")).toContain("new session");
  });
});

describe("a send", () => {
  it("goes with its own request id, shows at once, and becomes the server's entry", async () => {
    let answer!: (v: unknown) => void;
    api.mockImplementationOnce(() => new Promise((r) => (answer = r)));
    F.sendSay({ text: "fix the invoice rounding", mode: "auto", here: null });
    const [path, opts] = api.mock.calls[0];
    expect(path).toBe("/api/home/say");
    expect(opts.method).toBe("POST");
    expect(opts.json).toMatchObject({ text: "fix the invoice rounding", mode: "auto", via: "home" });
    expect(opts.json.request_id).toMatch(/^[A-Za-z0-9-]{8,64}$/);
    // Before the server answers: on screen, never lost.
    const sending = draw(F.PendingSends);
    expect(sending).toContain("fix the invoice rounding");
    expect(sending).toContain("Sending…");
    answer({ entry: entry("h1", { text: "fix the invoice rounding" }) });
    await flush();
    expect(draw(F.PendingSends)).toBe("");
    const page = queryClient.getQueryData<{ entries: HomeEntry[] }>(HOME_KEY);
    expect(page?.entries.map((e) => e.id)).toEqual(["h1"]);
  });

  it("that didn't go stays with its words and the server's reason, one press from going again with the same id", async () => {
    api.mockRejectedValueOnce(new ApiError(409, "Conflict", { error: "Home's agent is off: turn on the Assistant setting." }));
    F.sendSay({ text: "what runs on rig?", mode: "ask", here: null });
    const first = api.mock.calls[0][1].json.request_id;
    await flush();
    const failed = draw(F.PendingSends);
    expect(failed).toContain("Didn&#x27;t go");
    expect(failed).toContain("what runs on rig?");
    expect(failed).toContain("Home&#x27;s agent is off");
    expect(failed).toContain("Send again");
    api.mockResolvedValueOnce({ entry: entry("h2") });
    F.sendSay({ text: "what runs on rig?", mode: "ask", here: null, request_id: first });
    expect(api.mock.calls[1][1].json.request_id).toBe(first);
    await flush();
    expect(draw(F.PendingSends)).toBe("");
  });

  it("never waits for the server while typing: the field writes the draft, nothing else", () => {
    const src = code("components/home/HomeField.tsx");
    const onChange = src.slice(src.indexOf("const write = "), src.indexOf("const send = "));
    expect(onChange).toContain("topBoxDraft.save(t)");
    expect(onChange).not.toMatch(/api\(|fetch\(|await/);
  });
});

describe("a leg's buttons", () => {
  it("draws a held part's places, up to four, one a line, each with its reason, numbered 1 to 4", () => {
    const held = leg("l1", {
      state: "held",
      why: "invoice-pdf on rig changed upload.py today",
      choices: [
        { label: "invoice-pdf · rig", to: { kind: "session", title: "invoice-pdf", why: "It changed upload.py today, and the words name the upload limit it was asked about this morning" } },
        { label: "api-auth · laptop (this one)", to: { kind: "session", title: "api-auth", why: "Same project" } },
        { label: "billing-export · rig", to: { kind: "session", title: "billing-export", why: "It names export" } },
        { label: "A new session", to: { kind: "new", why: "Nothing open does it yet" } },
        { label: "Save as an idea", to: { kind: "idea" } },
      ],
      undo: { can: true, words: "Takes it back before it goes." },
    });
    const html = draw(Acts.LegActs, { entry: entry("h1", { legs: [held], state: "needs_you" }), leg: held });
    const labels = ["invoice-pdf · rig", "api-auth · laptop (this one)", "billing-export · rig", "A new session"];
    let at = -1;
    for (const l of labels) {
      expect(html.indexOf(l)).toBeGreaterThan(at);
      at = html.indexOf(l);
    }
    // Four, not five; the reason whole, beside its place.
    expect(html).not.toContain("Save as an idea<");
    expect(html.match(/class="home-held-row"/g)).toHaveLength(4);
    expect(html).toContain("It changed upload.py today, and the words name the upload limit it was asked about this morning");
    expect(html).toContain('<kbd class="home-held-n">4</kbd>');
    // A held part goes nowhere yet: its Undo drops it.
    expect(html).toContain(">Take it back<");
    expect(html).not.toContain(">Undo<");
    // The reason wraps, never cut.
    const css = code("components/home/home.css");
    expect(css).toMatch(/\.home-held-why \{[^}]*white-space: normal;[^}]*overflow-wrap: anywhere;/);
    expect(css).not.toMatch(/\.home-held-why \{[^}]*text-overflow/);
  });
  it("1 to 4 pick a held part's place while its list has the keyboard", () => {
    expect(Acts.HELD_MAX).toBe(4);
    expect(Acts.heldKey({ key: "1" }, 4)).toBe(0);
    expect(Acts.heldKey({ key: "4" }, 4)).toBe(3);
    expect(Acts.heldKey({ key: "3" }, 2)).toBe(-1);
    expect(Acts.heldKey({ key: "5" }, 4)).toBe(-1);
    expect(Acts.heldKey({ key: "1", ctrlKey: true }, 4)).toBe(-1);
    expect(Acts.heldKey({ key: "a" }, 4)).toBe(-1);
    expect(code("components/home/homeActs.tsx")).toContain('pick={(i) => run({ act: "pick", choice: i })}');
    // A held part is also a Needs you card (core.decisions_home): its rows
    // there press the same pick.
  });
  it("offers Send it again on a part that didn't go, and Undo only while Undo can", () => {
    const failed = leg("l1", { state: "failed", error: "rig is off" });
    expect(draw(Acts.LegActs, { entry: entry("h1"), leg: failed })).toContain("Send it again");
    const waiting = leg("l1", { state: "waiting", seconds_left: 4, undo: { can: true, words: "Takes it back before it goes." } });
    expect(draw(Acts.LegActs, { entry: entry("h1"), leg: waiting })).toContain("Undo");
    const sent = leg("l1", { state: "sent", undo: { can: false, words: "It reached the session." } });
    // A prompt typed in can't be taken back: corrected, or moved.
    const html = draw(Acts.LegActs, { entry: entry("h1"), leg: sent });
    expect(html).not.toContain(">Undo<");
    expect(html).toContain("Send a correction…");
    expect(html).toContain("Move it…");
  });
  it("sends the pick and the undo to Home's server, which reaches the right computer", async () => {
    api.mockResolvedValueOnce({ entry: entry("h1") });
    await Acts.legAct("h1", "l1", { act: "pick", choice: 1 });
    expect(api).toHaveBeenCalledWith("/api/home/leg", { method: "POST", json: { entry: "h1", leg: "l1", act: "pick", choice: 1 } });
    expect(codeFilesWith("/api/dispatch").filter((p) => p.includes("components/home/"))).toEqual([]);
  });
  it("counts a waiting part down from what the server sent once", () => {
    const e = A.stampEntry(entry("h1", { legs: [leg("l1", { state: "waiting", seconds_left: 5 })] }), NOW * 1000);
    expect(e.legs[0].goes_at).toBe(NOW + 5);
  });
});

describe("a session's question", () => {
  const asking = leg("l1", { state: "sent", session_state: "asks", asking: { kind: "question", text: "Use the shop's address or the billing one?" } });
  const e = entry("h1", { legs: [asking], state: "needs_you" });
  const card = {
    session: { title: "invoice-pdf", device: "rig" },
    answer: {
      shape: "question",
      title: "Use the shop's address or the billing one?",
      answers: [
        { n: "1", key: "1", label: "The shop's address", says: "", kind: "choice" },
        { n: "2", key: "2", label: "The billing address", says: "", kind: "choice" },
      ],
    },
  };
  it("is answered in place with the one answer block, every answer whole", async () => {
    const { AnswerBlock } = await import("../components/decisions/AnswerBlock");
    const model = Acts.legAnswerModel([card], asking);
    const html = draw(AnswerBlock, { title: "rig::invoice-pdf", model, active: false });
    expect(html).toContain("The shop&#x27;s address");
    expect(html).toContain("The billing address");
    expect(code("components/home/homeActs.tsx")).toContain("<AnswerBlock title={row} model={model} active={false} />");
    expect(code("components/home/homeActs.tsx")).toContain("legAnswerModel(cards, leg)");
  });
  it("finds the card of the leg's session on the leg's computer, and only that one", () => {
    expect(Acts.legAnswerModel([card], asking)?.answers.map((a) => a.label)).toEqual(["The shop's address", "The billing address"]);
    expect(Acts.legAnswerModel([{ ...card, session: { title: "rig::invoice-pdf" } }], asking)).not.toBeNull();
    expect(Acts.legAnswerModel([{ ...card, session: { title: "invoice-pdf", device: "laptop" } }], asking)).toBeNull();
    expect(Acts.legAnswerModel([{ ...card, session: { title: "invoice-pdf" } }], { ...asking, this_computer: true })).not.toBeNull();
    expect(Acts.legAnswerModel(null, asking)).toBeNull();
  });
  it("with no card yet, shows the question's words and the ask cards' own door", () => {
    const html = draw(Acts.LegAnswer, { leg: asking });
    expect(html).toContain("Use the shop&#x27;s address or the billing one?");
    expect(html).toContain("Open the question");
    expect(code("components/home/homeActs.tsx")).toContain("openAsk(row)");
  });
  it("puts no answer block on any tab of the session: its terminal answers, Needs you has the card", () => {
    expect(code("components/grid/Pane.tsx")).not.toContain("TileAnswer");
  });
  it("reads the words from row.asking's text, and says something plain for a dialog not read yet", () => {
    expect(A.askingWords({ kind: "question", text: "Which one?" })).toBe("Which one?");
    expect(A.askingWords({ kind: "dialog", text: null })).toBe("Asks you something");
    expect(draw(Acts.LegAnswer, { leg: leg("l1", { asking: { kind: "dialog", text: null } }) })).toContain("Asks you something");
  });
  it("stops counting once it was answered here, in the same press as the strip and Needs you", () => {
    const none: (r: string) => boolean = () => false;
    const answered = (r: string) => r === "rig::invoice-pdf";
    expect(A.needsYou(e, none)).toBe(true);
    expect(A.needsYou(e, answered)).toBe(false);
    expect(A.homeRowLine([e], 0, answered)).toBe("");
    // A held part or a confirm still needs you.
    expect(A.needsYou({ ...e, legs: [asking, leg("l2", { state: "held" })] }, answered)).toBe(true);
    // Read from the answer log every answer surface writes, not a second record.
    expect(code("components/home/homeActs.tsx")).toContain("subscribeAnswers");
  });
});

describe("the confirm", () => {
  const confirm = { id: "c1", act: "close" as const, targets: [{ session: "docs-typo", computer: "laptop" }, { session: "web-copy", computer: "mac-mini" }], words: "Close 2 merged sessions?", state: "asked" as const };
  const e = entry("h9", { legs: [leg("l1", { kind: "home", session: null, computer: null })], reply: { state: "done", text: "Two are merged.", confirm }, state: "needs_you" });

  it("asks with the act and its count, and Not now", () => {
    expect(A.confirmButton(confirm)).toBe("Close 2");
    expect(A.confirmButton({ act: "merge", targets: [{ session: "invoice-pdf", computer: "rig" }] })).toBe("Merge invoice-pdf");
    const html = draw(Acts.ConfirmBlock, { entry: e });
    expect(html).toContain("Close 2 merged sessions?");
    expect(html).toContain("Close 2");
    expect(html).toContain("Not now");
  });
  it("is only a person's press: a script's click is not one, and nothing else calls it", () => {
    expect(Acts.personPressed({ isTrusted: true })).toBe(true);
    expect(Acts.personPressed({ isTrusted: false })).toBe(false);
    expect(Acts.personPressed({})).toBe(false);
    const callers = codeFilesWith("/api/home/confirm");
    expect(callers).toEqual(["components/home/homeActs.tsx"]);
    expect(code(callers[0]).split("/api/home/confirm").length - 1).toBe(1);
    const block = code("components/home/homeActs.tsx");
    const press = block.slice(block.indexOf("const press ="), block.indexOf('"/api/home/confirm"'));
    expect(press).toContain("personPressed(ev)");
  });
  it("shows what came of it, each target with its computer", () => {
    const done = { ...e, reply: { ...e.reply!, confirm: { ...confirm, state: "done" as const, results: [{ session: "docs-typo", computer: "laptop", ok: true, words: "Closed" }, { session: "web-copy", computer: "mac-mini", ok: false, words: "Has changes not pushed" }] } } };
    const html = draw(Acts.ConfirmBlock, { entry: done });
    expect(html).not.toContain("Not now");
    expect(html).toContain("docs-typo</b> · laptop: Closed");
    expect(html).toContain("web-copy</b> · mac-mini: Has changes not pushed");
  });
});

it("makes request ids the server takes", () => {
  for (let i = 0; i < 20; i++) expect(A.newRequestId()).toMatch(/^[A-Za-z0-9-]{8,64}$/);
});

describe("where Home opens", () => {
  it("opens large over the grid by default, so no terminal shrinks; Dock as a tile is kept; Open large is kept", async () => {
    const O = await import("../components/home/homeOpen");
    const { useUi } = await import("../state/store");
    const kept = new Map<string, string>();
    vi.stubGlobal("localStorage", {
      getItem: (k: string) => kept.get(k) ?? null,
      setItem: (k: string, v: string) => void kept.set(k, v),
      removeItem: (k: string) => void kept.delete(k),
    });
    vi.stubGlobal("requestAnimationFrame", () => 0);
    if (useUi.getState().specialOpen.includes("home")) useUi.getState().toggleSpecial("home");
    expect(O.homePlace()).toBe("over");
    O.openHome();
    expect(useUi.getState().specialOpen).not.toContain("home");
    O.dockHome();
    expect(O.homePlace()).toBe("tile");
    expect(useUi.getState().specialOpen).toContain("home");
    O.closeHomeOver();
    O.openHome();
    expect(useUi.getState().specialOpen).toContain("home");
    O.liftHome();
    expect(O.homePlace()).toBe("over");
    expect(useUi.getState().specialOpen).not.toContain("home");
    O.closeHomeOver();
    vi.unstubAllGlobals();
  });
  it("sends no hidden session as here: none while Home is open large, the focused one with Home as a tile", async () => {
    // The desktop walk: a task typed over Home was held with "Not sure
    // add-readme… is on this", the grid's focused session under Home.
    const O = await import("../components/home/homeOpen");
    const { useUi } = await import("../state/store");
    const kept = new Map<string, string>();
    vi.stubGlobal("localStorage", {
      getItem: (k: string) => kept.get(k) ?? null,
      setItem: (k: string, v: string) => void kept.set(k, v),
      removeItem: (k: string) => void kept.delete(k),
    });
    vi.stubGlobal("requestAnimationFrame", () => 0);
    if (useUi.getState().specialOpen.includes("home")) useUi.getState().toggleSpecial("home");
    O.closeHomeOver();
    expect(O.hereFor("add-readme")).toBe("add-readme");
    O.openHome();
    expect(O.hereFor("add-readme")).toBeNull();
    O.dockHome();
    expect(O.hereFor("add-readme")).toBe("add-readme");
    O.liftHome();
    O.closeHomeOver();
    vi.unstubAllGlobals();
    // Both places a send starts read it.
    const top = code("components/omnibox/TopBox.tsx");
    expect(top).toContain("const hereNow = hereFor(useUi.getState().focused);");
    expect(top).toContain("const here = homeOver ? null : focusedNow;");
    expect(code("components/home/HomeField.tsx")).toContain("const here = homeOver ? null : focusedNow;");
    // Where a new session starts is still the focused session's project
    // (PR 645: without it "Start 3" stayed disabled and Enter started
    // nothing): the plan gets it, the router does not.
    expect(code("components/home/HomeField.tsx")).toContain("here={focusedNow || null}");
    expect(code("components/home/HomeField.tsx")).toContain("here: here || null, target:");
  });
  it("draws the large view inside the grid, with Dock as a tile, and the tile with Open large", () => {
    expect(code("components/grid/TerminalGrid.tsx")).toContain("<HomeOver />");
    expect(code("components/home/HomeOverView.tsx")).toContain("onClick={dockHome}");
    // The frame is the lazy chunk's too; app.js keeps only the slot.
    expect(code("components/home/HomeOver.tsx")).toContain("<pages.HomeOverView />");
    expect(code("lazyPages.ts")).toContain('export { HomeOverView } from "./components/home/HomeOverView";');
    expect(code("components/grid/SpecialPane.tsx")).toContain("onClick={liftHome}");
  });
});

describe("the field in a small tile", () => {
  it("is one line until it has the keyboard or words; the choices and Send come then", () => {
    const css = code("components/home/home.css");
    expect(css).toContain("container: home-tile / size");
    expect(css).toMatch(/@container home-tile \(max-height: 560px\)/);
    expect(css).toContain(".home-field:not(:focus-within):not(.has-text) .home-field-foot");
    topBoxDraft.save("");
    expect(draw(F.HomeField, { agent: { enabled: true } })).toContain('class="home-field"');
    topBoxDraft.save("words");
    expect(draw(F.HomeField, { agent: { enabled: true } })).toContain('class="home-field has-text"');
    topBoxDraft.save("");
  });
});
