/**
 * Picking a session while Decisions shows always does something visible
 * (docs/web-ui.md "Picking a session in Decisions"). The owner: "it is weird
 * to click on sessions and for it to do absolutely nothing in the decisions
 * page". In the preview (scenario todo) a click on api-auth (working, nothing
 * waiting) left the deck where it was — worse, it reset the deck to its
 * first card — and a click on a session that was only on Left over or
 * Couldn't do stayed on Needs you. lib/decisionsPick says what a pick means;
 * selectSession asks it; DecisionsView applies it and the rail follows the
 * card in front.
 */
import { afterEach, describe, expect, it } from "vitest";
import { decisionsPick, doorStart, goneLine, pickInDecisions, setDecisionsPicker, type PickSources } from "../lib/decisionsPick";
import { code } from "./sourceText";

const base: PickSources = {
  tab: "waiting",
  front: "billing-export",
  waiting: ["billing-export", "mobile-push", "theme-toggle"],
  elsewhere: [],
  couldnt: ["db-migration"],
  leftovers: ["invoice-cleanup", "theme-toggle"],
};

describe("what a pick does in Decisions", () => {
  it("a session with a card: the card comes to the front, on Needs you", () => {
    expect(decisionsPick("mobile-push", base)).toEqual({ kind: "show", tab: "waiting", target: "mobile-push", unscope: false });
  });

  it("a session that needs nothing: Decisions makes way and the session opens", () => {
    expect(decisionsPick("api-auth", base)).toEqual({ kind: "open", why: "nothing" });
    expect(decisionsPick("", base)).toEqual({ kind: "open", why: "nothing" });
  });

  it("the session already in front: a second pick does nothing, so the card (and its Y) stays", () => {
    expect(decisionsPick("billing-export", base)).toEqual({ kind: "stay" });
    // In front on another tab too.
    expect(decisionsPick("invoice-cleanup", { ...base, tab: "leftovers", front: "invoice-cleanup" }).kind).toBe("stay");
  });

  it("an item on another tab: that tab, with the item picked", () => {
    expect(decisionsPick("db-migration", base)).toEqual({ kind: "show", tab: "couldnt", target: "db-migration", unscope: false });
    expect(decisionsPick("invoice-cleanup", base)).toEqual({ kind: "show", tab: "leftovers", target: "invoice-cleanup", unscope: false });
  });

  it("the tab showing is looked at first, then Needs you", () => {
    // theme-toggle is ready to check AND left over.
    expect(decisionsPick("theme-toggle", { ...base, front: "" })).toMatchObject({ kind: "show", tab: "waiting" });
    expect(decisionsPick("theme-toggle", { ...base, tab: "leftovers", front: "" })).toMatchObject({ kind: "show", tab: "leftovers" });
    // From Your list (no session items there): Needs you.
    expect(decisionsPick("mobile-push", { ...base, tab: "todo", front: "" })).toMatchObject({ kind: "show", tab: "waiting" });
  });

  it("outside the scope (a device header's count): shown, with the scope cleared", () => {
    const scoped = { ...base, waiting: ["billing-export"], elsewhere: ["mac-mini::deploy"] };
    expect(decisionsPick("mac-mini::deploy", scoped)).toEqual({ kind: "show", tab: "waiting", target: "mac-mini::deploy", unscope: true });
    expect(decisionsPick("mobile-push", scoped)).toEqual({ kind: "open", why: "nothing" });
  });

  it("a decided or dismissed card is not live: the session needs nothing now", () => {
    // The deck reports only its live cards (later ones included).
    expect(decisionsPick("mobile-push", { ...base, waiting: ["billing-export"] }).kind).toBe("open");
  });
});

describe("coming back through a plain door", () => {
  const has = (t: string) => ["billing-export", "mobile-push"].includes(t);
  const back = { tab: "waiting" as const, target: "mobile-push" };

  it("left by picking a session with nothing waiting: back where you were", () => {
    expect(doorStart({ target: "api-auth", back }, has)).toEqual(back);
    expect(doorStart({ target: "api-auth", back: { tab: "leftovers", target: "invoice-cleanup" } }, has)).toEqual({
      tab: "leftovers",
      target: "invoice-cleanup",
    });
  });

  it("the session you are on has something waiting: it starts there", () => {
    expect(doorStart({ target: "billing-export", back }, has)).toEqual({ tab: "waiting", target: "billing-export" });
  });

  it("a door that names a tab, or no memory: as asked", () => {
    expect(doorStart({ target: "", tab: "couldnt", back }, has)).toEqual({ tab: "couldnt", target: "" });
    expect(doorStart({ target: "api-auth" }, has)).toEqual({ tab: "waiting", target: "api-auth" });
  });
});

describe("the picker seam", () => {
  afterEach(() => setDecisionsPicker(null));

  it("with no Decisions mounted, a pick opens the session", () => {
    expect(pickInDecisions("mobile-push")).toBe("open");
  });

  it("asks the mounted view", () => {
    const asked: string[] = [];
    setDecisionsPicker((t) => (asked.push(t), "shown"));
    expect(pickInDecisions("mobile-push")).toBe("shown");
    expect(asked).toEqual(["mobile-push"]);
  });
});

describe("the wiring", () => {
  it("selectSession asks Decisions first, and makes way when told to open", () => {
    const src = code("lib/sessionActions.ts");
    expect(src).toContain('if (ui.view === "decisions" && !isPopoutWindow() && !opts?.stay) {');
    expect(src).toContain('if (!opts?.open && !opts?.voice && pickInDecisions(title) === "shown") return;');
    // Decisions in its own window: the card comes forward there, unraised.
    expect(src).toContain('postLink({ t: "todo", target: title, pick: true });');
  });

  it("commands that name a session open it; following a guest leaves Decisions alone", () => {
    expect(code("components/palette/CommandPalette.tsx")).toContain("run: () => selectSession(inst.title, { open: true }),");
    expect(code("components/omnibox/TopBox.tsx")).toContain("run: () => selectSession(r.title, { open: true }),");
    expect(code("components/outbox/WaitingRow.tsx")).toContain("selectSession(title, { open: true });");
    expect(code("lib/guestFocus.ts")).toContain("selectSession(title, { noKeyboard: true, stay: true });");
    // Thread, Map, Diff and a file (the Diff tab's file view) name a tab of the session.
    expect(code("state/store.ts").split("_selectSession(title, { noKeyboard: true, open: true })").length - 1).toBe(4);
  });

  it("the view registers the picker, follows the front on the rail and remembers where it was", () => {
    const view = code("components/decisions/DecisionsView.tsx");
    expect(view).toContain("setDecisionsPicker((title) => {");
    expect(view).toContain("const out = decisionsPick(title, sources.current);");
    expect(view).toContain("if (ui.focused !== waitingFront) ui.setFocused(waitingFront);");
    expect(view).toContain("useUi.getState().setDeckReturn({ tab: here.current.tab, target: here.current.front, card: topCard.current || undefined });");
    // The old focus watcher made every focus change a door: a session with
    // no card reset the deck, and a rail that follows the deck would loop.
    expect(view).not.toContain("seenFocus");
    // A card put Later comes back when it is picked.
    expect(view).toContain("setLater((l) => (l.includes(hit.key) ? l.filter((k) => k !== hit.key) : l));");
  });

  it("the view's ? says the rule", () => {
    expect(code("components/decisions/DecisionsView.tsx")).toContain("DECISIONS_PICK_HELP}");
  });

  it("a plain door carries where Decisions was left", () => {
    const store = code("state/store.ts");
    expect(store).toContain("const plain = opts.target === undefined && !opts.tab;");
    expect(store).toContain("...(plain && get().deckReturn ? { back: get().deckReturn } : {}),");
  });

  it("the window takes a main-window pick without being raised", () => {
    const app = code("popout/ViewApp.tsx");
    expect(app).toContain("if (target) pickInDecisions(target);");
    expect(code("lib/windowLink.ts")).toContain('else if (m.t === "todo") h.todo?.(m.target ?? null, !!m.pick);');
  });

  it("Couldn't do and Left over pick the session a pick brought there", () => {
    expect(code("components/todo/TodoDialog.tsx")).toContain(
      'if (view === "couldnt") return <CouldntDoView onLeave={leave} target={target} nonce={nonce} />;'
    );
    expect(code("components/todo/CouldntDoView.tsx")).toContain('items.find((i) => i.session === target && i.state === "open")');
    expect(code("components/tidy/TidyView.tsx")).toContain('(picked ? " is-picked" : "")');
  });
});

describe("goneLine: a link to something that no longer waits", () => {
  it("names the session, or says that one is over", () => {
    expect(goneLine("worker-schema")).toBe("worker-schema isn’t waiting on you now");
    expect(goneLine("")).toBe("That one is no longer waiting on you");
  });
});
