/** SPEC §14, end to end (T-130): every 0.24 address lands where §14.1 says,
 * driven through the real hash installer (lib/surfaceHash
 * installSurfaceHash) on a fake window; every §14.2 key does its 1.0 job,
 * driven through the real dispatcher (lib/keymap installKeymap) on a fake
 * document; and a person's own 0.24 keys (`mf_keymap`, as 0.24 saved it)
 * keep their actions. */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

/** A Map-backed localStorage, installed BEFORE the store module loads. */
const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});

const { useUi } = await import("../state/store");
const { installSurfaceHash } = await import("../lib/surfaceHash");
const { useRoutesTab } = await import("../components/routes/RoutesPage");
const { resolvePlace, SECTIONS } = await import("../components/settings/SettingsDialog");
const { takeHomeNew } = await import("../components/home/homeOpen");

/** New asked for: Home's field with New session chosen (1.0's + New, the
 * dialog's full form under its Options). Taken, so the next press is read
 * fresh. */
const newAsked = () => takeHomeNew() !== null;

// --- §14.1 Places ------------------------------------------------------------

/** Load the app on `hash`; returns the addresses it wrote. */
function land(hash: string): { calls: string[]; off: () => void } {
  const loc = { pathname: "/", search: "", hash };
  const calls: string[] = [];
  const win = {
    location: loc,
    history: {
      pushState: (_d: unknown, _u: string, url: string) => {
        calls.push("push " + url);
        loc.hash = url.slice(url.indexOf("#")) || "";
      },
      replaceState: (_d: unknown, _u: string, url: string) => {
        calls.push("replace " + url);
        loc.hash = url.includes("#") ? url.slice(url.indexOf("#")) : "";
      },
      back: () => {},
    },
    addEventListener: () => {},
    removeEventListener: () => {},
  } as unknown as Window;
  return { calls, off: installSurfaceHash(win) };
}

function fresh() {
  takeHomeNew();
  useUi.getState().closeDialog();
  useUi.setState({ view: "grid", focused: null, skyShelf: null });
  useRoutesTab.setState({ tab: "saved", savedId: "" });
}

describe("§14.1: every 0.24 address lands in 1.0", () => {
  beforeEach(fresh);

  it("no hash: Terminals, said as #terminals", () => {
    const { calls, off } = land("");
    expect(useUi.getState().view).toBe("grid");
    expect(calls).toEqual(["replace /#terminals"]);
    off();
  });

  it("#sky and #sky/<title>: Routes › Canvas", () => {
    let r = land("#sky");
    expect(useUi.getState().view).toBe("sky");
    expect(r.calls.at(-1)).toBe("replace /#routes/canvas");
    r.off();
    fresh();
    r = land("#sky/api-auth");
    expect(useUi.getState().view).toBe("sky");
    expect(useUi.getState().focused).toBe("api-auth");
    expect(r.calls.at(-1)).toBe("replace /#routes/canvas/api-auth");
    r.off();
  });

  it("#flights… (the forms surfaceHash already rewrote): on to the Routes and Incoming forms", () => {
    let r = land("#flights");
    expect(useUi.getState().view).toBe("sky");
    expect(r.calls.at(-1)).toBe("replace /#routes/canvas");
    r.off();
    fresh();
    r = land("#flights/schedule");
    expect(useUi.getState().openDialog).toBe("intake");
    expect(useUi.getState().dialogTarget).toMatch(/^scheduled/);
    expect(r.calls.at(-1)).toBe("replace /#incoming/scheduled");
    r.off();
    fresh();
    r = land("#flights/sources/tickets");
    expect(useUi.getState().openDialog).toBe("intake");
    expect(r.calls.at(-1)).toBe("replace /#incoming/tickets");
    r.off();
  });

  it("#decisions and #decisions/<title>: Needs you, started on that session's card", () => {
    let r = land("#decisions");
    expect(useUi.getState().view).toBe("decisions");
    expect(r.calls.at(-1)).toBe("replace /#needs-you");
    r.off();
    fresh();
    r = land("#decisions/api-auth");
    expect(useUi.getState().view).toBe("decisions");
    expect(useUi.getState().deckStart?.target).toBe("api-auth");
    expect(r.calls.at(-1)).toBe("replace /#needs-you/api-auth");
    r.off();
  });

  it("#new: New", () => {
    const r = land("#new");
    expect(useUi.getState().openDialog).toBe("new-session");
    r.off();
  });

  it("#intake/<tab>: Incoming on that tab, said as #incoming/<tab>", () => {
    const r = land("#intake/prs");
    expect(useUi.getState().openDialog).toBe("intake");
    expect(useUi.getState().dialogTarget).toBe("prs");
    expect(r.calls.at(-1)).toBe("replace /#incoming/prs");
    r.off();
  });

  it("#schedule (and #new/scheduled, #templates): Incoming › Scheduled", () => {
    for (const old of ["#schedule", "#new/scheduled", "#templates"]) {
      fresh();
      const r = land(old);
      expect(useUi.getState().openDialog, old).toBe("intake");
      expect(useUi.getState().dialogTarget, old).toMatch(/^scheduled/);
      expect(r.calls.at(-1), old).toBe("replace /#incoming/scheduled");
      r.off();
    }
  });

  it("#new/ideas (Ideas had no hash of its own) and #todo: Your list, in Needs you", () => {
    let r = land("#new/ideas");
    expect(useUi.getState().view).toBe("decisions");
    expect(useUi.getState().deckStart?.tab).toBe("todo");
    expect(r.calls.at(-1)).toBe("replace /#your-list");
    r.off();
    fresh();
    r = land("#todo");
    expect(useUi.getState().view).toBe("decisions");
    expect(useUi.getState().deckStart?.tab).toBe("todo");
    r.off();
  });

  it("a route's Running list: #routes/running", () => {
    const r = land("#routes/running");
    expect(useUi.getState().view).toBe("routes");
    expect(useRoutesTab.getState().tab).toBe("running");
    r.off();
  });

  it("#settings/<old screen>: the section that holds it now", () => {
    const r = land("#settings/connections");
    expect(useUi.getState().openDialog).toBe("settings");
    expect(useUi.getState().dialogTarget).toBe("connections");
    r.off();
    // The Settings page resolves the old screen to its 1.0 section (§9.3).
    expect(resolvePlace("connections", SECTIONS)).toEqual({ kind: "section", section: "connections", sub: "" });
    expect(resolvePlace("health/connections", SECTIONS)).toEqual({ kind: "section", section: "connections", sub: "" });
    // Access & security: §14.1's `#settings/access`, and the old key too.
    expect(resolvePlace("security", SECTIONS)).toEqual({ kind: "section", section: "security", sub: "" });
    expect(resolvePlace("access", SECTIONS)).toEqual({ kind: "section", section: "security", sub: "" });
  });

  it("#behaviors… and #verify…: unchanged targets (#verify said as #behaviors)", () => {
    let r = land("#behaviors");
    expect(useUi.getState().view).toBe("sky");
    r.off();
    fresh();
    r = land("#verify");
    expect(r.calls.at(-1)).toBe("replace /#behaviors");
    r.off();
  });
});

// --- §14.2 Keyboard ----------------------------------------------------------

const km = await import("../lib/keymap");

type Handler = (e: KeyboardEvent) => void;
const g = globalThis as Record<string, unknown>;
const prevDoc = g.document;
const prevWin = g.window;
let listeners: Record<string, Handler[]> = {};
let offKeys: () => void = () => {};
const host = {
  togglePalette: vi.fn(),
  toggleShortcuts: vi.fn(),
  focusFilter: vi.fn(),
  cycleWindow: vi.fn(),
  rowAt: () => null,
  openDoctor: vi.fn(),
};

function installKeys() {
  listeners = {};
  g.document = {
    activeElement: null,
    getElementById: () => null,
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener: (t: string, fn: Handler) => (listeners[t] ||= []).push(fn),
    removeEventListener: (t: string, fn: Handler) => {
      listeners[t] = (listeners[t] || []).filter((f) => f !== fn);
    },
    documentElement: { classList: { toggle: () => {}, contains: () => false } },
  };
  const win = new EventTarget() as unknown as Record<string, unknown>;
  g.window = win;
  offKeys = km.installKeymap(host);
}

function press(key: string, mods: Partial<KeyboardEvent> = {}) {
  const ev = {
    key,
    ctrlKey: false,
    metaKey: false,
    shiftKey: false,
    altKey: false,
    repeat: false,
    ...mods,
    defaultPrevented: false,
    preventDefault() {
      ev.defaultPrevented = true;
    },
    stopPropagation() {},
  };
  for (const fn of listeners.keydown || []) fn(ev as unknown as KeyboardEvent);
  return ev;
}

const ALT = { altKey: true };
const CTRL = { ctrlKey: true };

describe("§14.2: the keys", () => {
  beforeEach(() => {
    fresh();
    installKeys();
    vi.clearAllMocks();
  });
  afterEach(() => {
    offKeys();
    km.resetAllOverrides();
    g.document = prevDoc;
    g.window = prevWin;
    vi.restoreAllMocks();
  });

  it("Ctrl+P, Ctrl+Shift+P and Alt+P (the Router's key) open the top box", () => {
    press("p", CTRL);
    press("P", { ctrlKey: true, shiftKey: true });
    press("p", ALT);
    expect(host.togglePalette).toHaveBeenCalledTimes(3);
  });

  it("Alt+N and Ctrl+N: New", () => {
    press("n", ALT);
    expect(newAsked()).toBe(true);
    fresh();
    press("n", CTRL);
    expect(newAsked()).toBe(true);
  });

  it("Alt+I: Incoming › Arrived; Alt+S: Incoming › Scheduled", () => {
    press("i", ALT);
    expect(useUi.getState().openDialog).toBe("intake");
    expect(useUi.getState().dialogTarget || "").not.toMatch(/^scheduled/);
    fresh();
    press("s", ALT);
    expect(useUi.getState().openDialog).toBe("intake");
    expect(useUi.getState().dialogTarget).toMatch(/^scheduled/);
  });

  it("Alt+T: Your list, in Needs you; Alt+J: Needs you; Alt+R: Routes", () => {
    press("t", ALT);
    expect(useUi.getState().view).toBe("decisions");
    expect(useUi.getState().deckStart?.tab).toBe("todo");
    fresh();
    press("j", ALT);
    expect(useUi.getState().view).toBe("decisions");
    fresh();
    press("r", ALT);
    expect(useUi.getState().view).toBe("routes");
  });

  it("Ctrl+Y cycles Terminals → Routes → Needs you", () => {
    press("y", CTRL);
    expect(useUi.getState().view).toBe("routes");
    press("y", CTRL);
    expect(useUi.getState().view).toBe("decisions");
    press("y", CTRL);
    expect(useUi.getState().view).toBe("grid");
  });

  it("Alt+M is still the voice key (the open question's default: unchanged from 0.24)", () => {
    const heard: string[] = [];
    (g.window as EventTarget).addEventListener(km.VOICE_ASSISTANT_EVENT, () => heard.push("assistant"));
    press("m", ALT);
    expect(heard).toEqual(["assistant"]);
  });

  it("Ctrl+Shift+L is light/dark; Ctrl+K stays the chord prefix", () => {
    expect(km.defaultCombosFor("theme")).toEqual([expect.objectContaining({ key: "l", mod: true, shift: true })]);
    expect(km.chordKeyFor("c")).toBeTruthy();
  });
});

// --- Custom bindings carry over (§14.2, last line) ----------------------------

/** Every keymap id 0.24 had (`git show v0.24.0:frontend/src/lib/keymap.ts`;
 * tests/unit/test_keymap_carry_over.py reads the tag and holds this list to
 * it). */
const IDS_0_24 = [
  "assistant",
  "close",
  "cycle",
  "decisions",
  "filter",
  "flock",
  "hub",
  "intake",
  "new",
  "palette",
  "popout",
  "reload",
  "reopen",
  "router",
  "schedule",
  "sheet",
  "sidebar",
  "talk",
  "todo",
  "verify",
  "view",
  "workers",
];

describe("a person's own 0.24 keys keep their actions", () => {
  it("every 0.24 action id is still an action: a binding saved under it still applies", () => {
    const now = new Set(km.KEYMAP.map((e) => e.id).filter(Boolean));
    expect(IDS_0_24.filter((id) => !now.has(id))).toEqual([]);
  });

  it("0.24's saved keymap (New on Alt+Shift+N): New opens on it, and no longer on Alt+N", async () => {
    storage.set(
      "mf_keymap",
      JSON.stringify({
        keys: {
          decisions: [{ key: "d", alt: true }],
          intake: [{ key: "t", alt: true, shift: true }],
          new: [{ key: "n", alt: true, shift: true }],
        },
        chords: {},
      })
    );
    km.reloadKeymap();
    try {
      expect(km.getKeyOverride("new")).toEqual([{ key: "n", alt: true, shift: true }]);
      installKeys();
      // Alt+Shift+N: New. The default Alt+N and Ctrl+N gave way to it.
      press("N", { altKey: true, shiftKey: true });
      expect(newAsked()).toBe(true);
      fresh();
      press("n", ALT);
      press("n", CTRL);
      expect(newAsked()).toBe(false);
      expect(useUi.getState().openDialog).toBeNull();
      // Their other two keys: Alt+D is Needs you, Alt+Shift+T Incoming.
      press("d", ALT);
      expect(useUi.getState().view).toBe("decisions");
      fresh();
      press("T", { altKey: true, shiftKey: true });
      expect(useUi.getState().openDialog).toBe("intake");
    } finally {
      offKeys();
      g.document = prevDoc;
      g.window = prevWin;
      storage.delete("mf_keymap");
      km.reloadKeymap();
    }
  });
});

describe("what an update keeps on the page", () => {
  it("shows the bars 0.24 showed to someone who never chose, and only to them", async () => {
    const { defaultHiddenBars, setUpdaterBarDefaults } = await import("../components/sidebar/barDefs");
    const old = ["ingestion", "assistant", "hub"];
    expect(old.every((k) => defaultHiddenBars().includes(k))).toBe(true);
    expect(setUpdaterBarDefaults(true)).toBe(true);
    try {
      expect(old.some((k) => defaultHiddenBars().includes(k))).toBe(false);
      expect(defaultHiddenBars()).toContain("prompts");
    } finally {
      setUpdaterBarDefaults(false);
    }
  });

  it("opens a pane left on Map on Diff while the Code tree is off", async () => {
    const { openableTabs } = await import("../lib/codeTreeSwitch");
    const saved = { a: "map", b: "shell" };
    expect(openableTabs(saved, false)).toEqual({ a: "diff", b: "shell" });
    expect(openableTabs(saved, true)).toBe(saved);
  });

  it("an old card address typed over Incoming lands on that card", () => {
    fresh();
    let pop: () => void = () => {};
    const loc = { pathname: "/", search: "", hash: "" };
    const set = (_d: unknown, _u: string, url: string) => {
      loc.hash = url.includes("#") ? url.slice(url.indexOf("#")) : "";
    };
    const off = installSurfaceHash({
      location: loc,
      history: { pushState: set, replaceState: set, back: () => {} },
      addEventListener: (_n: string, fn: () => void) => (pop = fn),
      removeEventListener: () => {},
    } as unknown as Window);
    useUi.getState().showSky("");
    useUi.getState().openDialogFor("intake", "scheduled");
    expect(loc.hash).toBe("#incoming/scheduled");
    loc.hash = "#decisions/release-notes";
    pop();
    expect(useUi.getState().openDialog).toBeNull();
    expect(useUi.getState().view).toBe("decisions");
    expect(useUi.getState().deckStart?.target).toBe("release-notes");
    expect(loc.hash).toBe("#needs-you/release-notes");
    off();
  });
});
