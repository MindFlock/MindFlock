/** Tear-off windows: a whole VIEW (the Sky, To-do) in a window of its own, the
 * "drop to pop out" edge, the windows talking to each other (lib/windowLink),
 * Alt+O, and the terminal handoff that keeps a popped-out session's scroll.
 *
 * Node has BroadcastChannel, so the cross-window messages are real ones: a
 * second channel on the same name stands in for the other window. */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  POP_VIEWS,
  VIEW_KEY_PREFIX,
  isPopoutWindow,
  isViewWindow,
  keyView,
  popoutMayWrite,
  popoutUrl,
  popoutView,
  poppedKeys,
  splitKeys,
  thisWindowKey,
  usePopouts,
  viewKey,
  viewPopoutSupported,
} from "../lib/popout";
import {
  LINK_CHANNEL,
  _resetLinkForTests,
  installMainLink,
  installPopoutLink,
  isLinkMsg,
  publishHeld,
  sameTitles,
  useHeld,
  type LinkMsg,
} from "../lib/windowLink";
import { trackDrag, useTearDrag } from "../components/grid/tearOff";
import { droppedView } from "../components/grid/viewTear";
import { poppedOutEntries } from "../components/PoppedOutMenu";
import { handOffTerms, inHandoff, leaveGridAction, sizeQuery } from "../lib/terminals";
import { useUi } from "../state/store";
import { popOutCurrent, selectSession } from "../lib/sessionActions";
import { _adoptForTests as adoptExperiments } from "../lib/experiments";

const g = globalThis as Record<string, unknown>;
const KEYS = ["location", "window", "document"] as const;
const had = Object.fromEntries(KEYS.map((k) => [k, k in g])) as Record<(typeof KEYS)[number], boolean>;
const prev = Object.fromEntries(KEYS.map((k) => [k, g[k]])) as Record<(typeof KEYS)[number], unknown>;

function at(search: string) {
  g.location = { search, origin: "http://h", pathname: "/", hash: "", protocol: "http:", host: "h" };
}

/** The other window: every message it hears. */
function otherWindow() {
  const got: LinkMsg[] = [];
  const c = new BroadcastChannel(LINK_CHANNEL);
  c.onmessage = (e) => got.push(e.data as LinkMsg);
  return { got, post: (m: unknown) => c.postMessage(m), close: () => c.close() };
}

const tick = () => new Promise((r) => setTimeout(r, 30));

beforeEach(() => {
  at("");
  usePopouts.getState().set([]);
  _resetLinkForTests();
});

afterEach(() => {
  for (const k of KEYS) {
    if (had[k]) g[k] = prev[k];
    else delete g[k];
  }
  usePopouts.getState().set([]);
  useTearDrag.getState().set(null);
  _resetLinkForTests();
  vi.useRealTimers();
});

describe("a view's window: its key, its URL, what kind of window this is", () => {
  it("a view's key is the shell's (electron/popouts.js VIEW_PREFIX)", () => {
    expect(VIEW_KEY_PREFIX).toBe("\u0001view:");
    expect(POP_VIEWS).toEqual(["sky", "todo"]);
    for (const v of POP_VIEWS) expect(keyView(viewKey(v))).toBe(v);
    expect(keyView("sky")).toBeNull();
    expect(keyView(VIEW_KEY_PREFIX + "grid")).toBeNull();
  });

  it("loads ?popview=<view>; a session's title still loads ?popout=", () => {
    expect(popoutUrl(viewKey("sky"), "http://h")).toBe("http://h/?popview=sky");
    expect(popoutUrl(viewKey("todo"), "http://h")).toBe("http://h/?popview=todo");
    expect(popoutUrl("sky", "http://h")).toBe("http://h/?popout=sky");
    expect(popoutView("?popview=todo")).toBe("todo");
    expect(popoutView("?popview=grid")).toBeNull();
  });

  it("a view's window is a pop-out (no notifications, no saved layout) and knows its key", () => {
    at("?popview=sky");
    expect(isPopoutWindow()).toBe(true);
    expect(isViewWindow()).toBe(true);
    expect(thisWindowKey()).toBe(viewKey("sky"));
    at("?popout=api");
    expect(isViewWindow()).toBe(false);
    expect(thisWindowKey()).toBe("api");
    at("");
    expect(isPopoutWindow()).toBe(false);
    expect(thisWindowKey()).toBeNull();
  });

  it("writes: the main window any key, a session's pop-out none, the Overview's window its own prefs", () => {
    at("");
    expect(popoutMayWrite("cs_mru")).toBe(true);
    at("?popout=api");
    expect(popoutMayWrite("cs_mru")).toBe(false);
    expect(popoutMayWrite("mf_sky_view")).toBe(false);
    at("?popview=sky");
    expect(popoutMayWrite("mf_sky_view")).toBe(true);
    expect(popoutMayWrite("mf_sky_flock")).toBe(true);
    expect(popoutMayWrite("cs_mru")).toBe(false);
    expect(popoutMayWrite("cs_gridrows")).toBe(false);
    at("?popview=todo");
    expect(popoutMayWrite("mf_sky_view")).toBe(false);
  });

  it("views go out from a wide browser window, and from a shell that says it opens views", () => {
    at("");
    g.window = { innerWidth: 1400 };
    // Settings › Experimental › Views in their own window (T-162): off, no
    // view goes out at all.
    adoptExperiments({ ui: { experimental: { items: {} } } });
    expect(viewPopoutSupported()).toBe(false);
    adoptExperiments({ ui: { experimental: { items: { "own-window": true } } } });
    expect(viewPopoutSupported()).toBe(true);
    // A desktop shell from before view windows: it would open a view's key as
    // a session that does not exist.
    g.window = { innerWidth: 1400, mfshell: {}, mfwin: { open: () => {} } };
    expect(viewPopoutSupported()).toBe(false);
    g.window = { innerWidth: 1400, mfshell: {}, mfwin: { views: true, open: () => {} } };
    expect(viewPopoutSupported()).toBe(true);
    // Never from a pop-out itself.
    at("?popview=sky");
    expect(viewPopoutSupported()).toBe(false);
  });
});

describe("the popped-out set holds sessions and views apart", () => {
  it("splits keys, and a dock drops one without touching the rest", () => {
    const k = splitKeys(["api", viewKey("sky"), "web", VIEW_KEY_PREFIX + "bogus", ""]);
    expect([...k.titles]).toEqual(["api", "web"]);
    expect([...k.views]).toEqual(["sky"]);
    usePopouts.getState().set(["api", viewKey("todo"), viewKey("sky")]);
    usePopouts.getState().drop("api");
    expect([...usePopouts.getState().titles]).toEqual([]);
    expect([...usePopouts.getState().views].sort()).toEqual(["sky", "todo"]);
    usePopouts.getState().drop(viewKey("sky"));
    expect(poppedKeys()).toEqual([viewKey("todo")]);
  });

  it("the top bar's list: views first, then sessions by name, each with Show and Back", () => {
    const rows = poppedOutEntries(new Set(["zeta", "alpha"]), new Set(["todo", "sky"]), (t) => (t === "zeta" ? "Aardvark" : t));
    expect(rows.map((r) => [r.kind, r.name])).toEqual([
      ["view", "Overview"],
      ["view", "Decisions"],
      ["session", "Aardvark"],
      ["session", "alpha"],
    ]);
    expect(rows.every((r) => typeof r.show === "function" && typeof r.back === "function")).toBe(true);
    expect(poppedOutEntries(new Set(), new Set(), (t) => t)).toEqual([]);
  });

  it("a view's grip dropped on the main window names the view, by name or key", () => {
    expect(droppedView("sky")).toBe("sky");
    expect(droppedView(viewKey("todo"))).toBe("todo");
    expect(droppedView("api")).toBeNull();
    expect(droppedView("")).toBeNull();
  });
});

describe("the windows' link (lib/windowLink)", () => {
  it("knows its messages and nothing else", () => {
    expect(isLinkMsg({ t: "held", titles: [] })).toBe(true);
    expect(isLinkMsg({ t: "held" })).toBe(false);
    expect(isLinkMsg({ t: "select", title: "a" })).toBe(true);
    expect(isLinkMsg({ t: "select", title: "" })).toBe(false);
    expect(isLinkMsg({ t: "dialog", name: "intake" })).toBe(true);
    expect(isLinkMsg({ t: "dock-view", view: "sky" })).toBe(true);
    expect(isLinkMsg({ t: "here", title: "a" })).toBe(false);
    expect(isLinkMsg("select")).toBe(false);
    expect(isLinkMsg(null)).toBe(false);
  });

  it("the main window says what its grid holds once per change, and again when asked", async () => {
    const other = otherWindow();
    const off = installMainLink({ select: () => {}, dialog: () => {} });
    publishHeld(["a", "b"]);
    publishHeld(["b", "a"]); // same set: nothing
    publishHeld(["a"]);
    await tick();
    expect(other.got).toEqual([
      { t: "held", titles: ["a", "b"] },
      { t: "held", titles: ["a"] },
    ]);
    other.post({ t: "held?" });
    await tick();
    expect(other.got[other.got.length - 1]).toEqual({ t: "held", titles: ["a"] });
    off();
    other.close();
    expect(sameTitles(["x", "y"], ["y", "x"])).toBe(true);
    expect(sameTitles(["x"], ["x", "x"])).toBe(false);
  });

  it("the main window acts on what a pop-out asks: select, dialog, the Overview's state, dock a view", async () => {
    const other = otherWindow();
    const select = vi.fn();
    const dialog = vi.fn();
    const dockView = vi.fn();
    const off = installMainLink({ select, dialog, dockView, sky: () => ({ focus: "api", mode: "one" }) });
    other.post({ t: "select", title: "api" });
    other.post({ t: "dialog", name: "intake", target: "github" });
    other.post({ t: "dock-view", view: "sky" });
    other.post({ t: "sky?" });
    other.post({ t: "bogus" });
    await tick();
    expect(select).toHaveBeenCalledWith("api");
    expect(dialog).toHaveBeenCalledWith("intake", "github");
    expect(dockView).toHaveBeenCalledWith("sky");
    expect(other.got).toContainEqual({ t: "sky", focus: "api", mode: "one", raise: false });
    off();
    other.close();
  });

  it("a pop-out asks what Terminals holds as it opens, then follows it", async () => {
    const other = otherWindow();
    const sky = vi.fn();
    const off = installPopoutLink({ sky });
    await tick();
    expect(other.got).toEqual([{ t: "held?" }, { t: "sky?" }]);
    other.post({ t: "held", titles: ["api", 3, "web"] });
    other.post({ t: "sky", focus: "web", mode: "all", raise: true });
    await tick();
    expect([...useHeld.getState().held]).toEqual(["api", "web"]);
    expect(sky).toHaveBeenCalledWith("web", "all", true);
    off();
    other.close();
  });
});

describe("the main window, while a view is out", () => {
  it("asking for the Overview raises its window, on the focused session; this window keeps Terminals", async () => {
    at("");
    const other = otherWindow();
    useUi.setState({ view: "grid", focused: "api", openDialog: null });
    usePopouts.getState().set([viewKey("sky")]);
    useUi.getState().setView("sky");
    expect(useUi.getState().view).toBe("grid");
    await tick();
    expect(other.got).toContainEqual({ t: "sky", focus: "api", mode: useUi.getState().skyMode, raise: true });
    other.close();
  });

  it("the Overview's own view switches back to Terminals when its window goes out from under it", () => {
    at("");
    useUi.setState({ view: "sky" });
    usePopouts.getState().set([viewKey("sky")]);
    useUi.getState().setView("sky");
    expect(useUi.getState().view).toBe("grid");
  });

  it("asking for Decisions (or an old To-do door) raises its window on the target, and opens nothing here", async () => {
    at("");
    const other = otherWindow();
    useUi.setState({ openDialog: null, view: "grid" });
    usePopouts.getState().set([viewKey("todo")]);
    useUi.getState().openDialogFor("todo", "api");
    expect(useUi.getState().openDialog).toBeNull();
    useUi.getState().openDecisions({ tab: "couldnt" });
    expect(useUi.getState().view).toBe("grid");
    await tick();
    expect(other.got).toContainEqual({ t: "todo", target: "api" });
    expect(other.got).toContainEqual({ t: "todo", target: "couldnt-do" });
    // Not out: the Decisions view, here.
    usePopouts.getState().set([]);
    useUi.getState().openDialogFor("todo");
    expect(useUi.getState().openDialog).toBeNull();
    expect(useUi.getState().view).toBe("decisions");
    useUi.setState({ view: "grid" });
    other.close();
  });

  it("Alt+O takes what is in front: Decisions or the Overview, else the focused session", () => {
    at("");
    adoptExperiments({ ui: { experimental: { items: { "own-window": true } } } });
    const open = vi.fn((..._args: unknown[]) => ({}));
    g.window = { innerWidth: 1400, outerHeight: 900, innerHeight: 860, screenX: 0, screenY: 0, open };
    g.document = { querySelector: () => null, querySelectorAll: () => [] };
    useUi.setState({ openDialog: null, view: "decisions", focused: "api" });
    popOutCurrent();
    expect(open.mock.calls[0][0]).toBe("http://h/?popview=todo");
    useUi.setState({ openDialog: null, view: "sky" });
    popOutCurrent();
    expect(open.mock.calls[1][0]).toBe("http://h/?popview=sky");
    // Another dialog is open: nothing goes out from behind it.
    useUi.setState({ openDialog: "settings" });
    popOutCurrent();
    expect(open).toHaveBeenCalledTimes(2);
    useUi.setState({ openDialog: null, view: "grid" });
  });
});

describe("in a view's window", () => {
  it("Decisions' 'open that session' goes to the main window", async () => {
    at("?popview=todo");
    const other = otherWindow();
    useUi.setState({ focused: null });
    selectSession("api");
    expect(useUi.getState().focused).toBeNull();
    await tick();
    expect(other.got).toContainEqual({ t: "select", title: "api" });
    other.close();
  });

  it("the Overview's window is the Overview: 'Terminals' brings the focused session up in the main window", async () => {
    at("?popview=sky");
    const other = otherWindow();
    useUi.setState({ view: "sky", focused: "web" });
    useUi.getState().setView("grid");
    expect(useUi.getState().view).toBe("sky");
    await tick();
    expect(other.got).toContainEqual({ t: "select", title: "web" });
    other.close();
  });
});

describe("the 'drop to pop out' edge", () => {
  it("shows while a tearable drag lasts, and goes when it ends", () => {
    g.document = { addEventListener: () => {}, removeEventListener: () => {} };
    g.window = { screenX: 0, screenY: 0, outerWidth: 1000, outerHeight: 800 };
    const drop = vi.fn();
    const edge = { label: "api", drop };
    const t = trackDrag(edge);
    expect(useTearDrag.getState().active).toBe(edge);
    // A drop on the edge is taken (dropEffect "move"): not also an outside end.
    expect(t.end({ dropEffect: "move", screenX: 990, screenY: 300 })).toBeNull();
    expect(useTearDrag.getState().active).toBeNull();
    // No edge for a drag that can't go out.
    trackDrag().end({ dropEffect: "none", screenX: 5, screenY: 5 });
    expect(useTearDrag.getState().active).toBeNull();
  });
});

describe("a popped-out terminal keeps its place", () => {
  it("a session moving to its own window is handed off, not released at once", () => {
    const s = { live: new Set(["a"]), hidden: new Set<string>(), popped: new Set(["a"]) };
    expect(leaveGridAction("a", s)).toBe("handoff");
    // Nothing attached here: nothing to hold.
    handOffTerms("not-attached", () => true);
    expect(inHandoff("not-attached")).toBe(false);
  });

  it("a new attach starts at the terminal's own size (no 24x80 reflow)", () => {
    expect(sizeQuery({ proposeDimensions: () => ({ rows: 40.7, cols: 132.2 }) })).toBe("?rows=40&cols=132");
    expect(sizeQuery({ proposeDimensions: () => undefined })).toBe("");
    expect(sizeQuery({ proposeDimensions: () => ({ rows: 1, cols: 1 }) })).toBe("");
    expect(sizeQuery({ proposeDimensions: () => ({ rows: NaN, cols: 80 }) })).toBe("");
    expect(
      sizeQuery({
        proposeDimensions: () => {
          throw new Error("not laid out");
        },
      })
    ).toBe("");
  });
});
