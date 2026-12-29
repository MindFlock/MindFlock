/** Round 4 — the main screen and its glue: calm decided before first paint,
 * one per-session menu, the pane's Task line and Resume, middle-truncated
 * names, surfaces in the URL hash, shortcut text from the live keymap, and a
 * quieter main screen. */

import { describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

/** A Map-backed localStorage, installed BEFORE the store module loads. */
const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});

const { useUi } = await import("../state/store");
const { CALM_HINT_KEY, calmDecision, readCalmHint, undecidedCalm, writeCalmHint } = await import("../lib/calm");
const { splitName } = await import("../lib/midName");
const { sessionMenu, hasUncommitted } = await import("../lib/sessionMenu");
const { actionCtx } = await import("../lib/sessionActionTable");
const { hashFor, parseHash, installSurfaceHash } = await import("../lib/surfaceHash");
const { useBehaviorsFocus, installVerifyRedirect } = await import("../lib/behaviorsFocus");
const { shortcutLabels } = await import("../lib/keymap");
const { browserReserved } = await import("../components/palette/ShortcutsSheet");
const { firstLine } = await import("../lib/format");
import type { Instance } from "../api/types";

describe("calm before first paint", () => {
  it("keeps the last server-made decision as a render hint", () => {
    storage.clear();
    expect(readCalmHint()).toBeNull();
    writeCalmHint(true);
    expect(storage.get(CALM_HINT_KEY)).toBe("1");
    expect(readCalmHint()).toBe(true);
    writeCalmHint(false);
    expect(readCalmHint()).toBe(false);
  });

  it("is undecided only while the server hasn't said enough", () => {
    // Setup record in flight, onboarded veteran: undecided (the hint answers).
    expect(calmDecision({ sessions: 1, status: undefined, onboarded: true })).toBeNull();
    // A fresh install decides at once; three sessions decide at once.
    expect(calmDecision({ sessions: 0, status: undefined, onboarded: false })).toBe(true);
    expect(calmDecision({ sessions: 3, status: undefined, onboarded: true })).toBe(false);
  });

  it("useCalm reads the hint only while undecided, and writes back the server's answer", () => {
    const hook = code("lib/useCalm.ts");
    expect(hook).toContain("if (decided !== null) writeCalmHint(decided);");
    expect(hook).toContain("if (decided !== null) return decided;");
    expect(hook).toContain("const hint = readCalmHint();");
    // No hint at all: calm until the server answers — never dense-then-calm
    // (r5-new finding 5: the full chrome flashed ~5 s on one load in three).
    expect(hook).toContain("return undecidedCalm(hint);");
    expect(undecidedCalm(null)).toBe(true);
    expect(undecidedCalm(false)).toBe(false);
    expect(undecidedCalm(true)).toBe(true);
  });
});

describe("middle truncation keeps the suffix that tells sessions apart", () => {
  it("splits long names with the numeric suffix in the tail", () => {
    const [head, tail] = splitName("add-readme-section-about-setup-2");
    expect(head + tail).toBe("add-readme-section-about-setup-2");
    expect(tail.endsWith("-2")).toBe(true);
    expect(tail.length).toBeGreaterThan(2);
    expect(splitName("short-2")).toEqual(["short-2", ""]);
    const [, t3] = splitName("fix the login flow (3)");
    expect(t3.endsWith("(3)")).toBe(true);
  });

  it("is drawn in the rail row and the pane title", () => {
    expect(code("components/sidebar/SidebarRow.tsx")).toContain("<MidName text={shown} />");
    expect(code("components/grid/Pane.tsx")).toContain("<MidName text={displayName} />");
  });
});

describe("one per-session menu", () => {
  const caps = { git: true, tailscale: true, ticketing: true, github: true };
  const menu = (o: Partial<Instance> = {}, opts = {}) => {
    const inst = { title: "s", status: "ready", branch: "me/b", folder: "/w/s", ...o } as Instance;
    return sessionMenu(inst, actionCtx("s", { inst, caps }), opts);
  };
  const keys = (m: ReturnType<typeof menu>) => m.groups.flatMap((g) => g.items.map((i) => i.key));

  it("groups Work · Ship · Session · Danger, rare items under More", () => {
    const m = menu();
    expect(m.groups.map((g) => g.id)).toEqual(["work", "ship", "session", "danger"]);
    expect(m.groups.find((g) => g.id === "danger")!.items.map((i) => i.key)).toEqual(["close", "delete"]);
    const more = m.more.map((i) => i.key);
    for (const rare of ["duplicate", "ide", "hide", "terminal", "map", "copy-path"]) expect(more).toContain(rare);
    for (const rare of ["duplicate", "ide", "hide"]) expect(keys(m)).not.toContain(rare);
    // Split is a mode of the one Workers… entry (under Session), not a row.
    expect(more).not.toContain("split");
    expect(m.groups.find((g) => g.id === "session")!.items.map((i) => i.key)).toContain("workers");
  });

  it("offers Commit… only once there is something to commit", () => {
    expect(keys(menu())).not.toContain("commit");
    expect(keys(menu({ diff_stat: { uncommitted: { files: 1, additions: 0, deletions: 0 } } } as Partial<Instance>))).toContain(
      "commit"
    );
    expect(hasUncommitted({ diff_stat: null } as Partial<Instance>)).toBe(false);
  });

  it("the pane leaves out the tabs its header shows and adds history", () => {
    const m = menu({}, { visibleTabs: ["shell", "map"], onHistory: () => {} });
    const more = m.more.map((i) => i.key);
    expect(more).not.toContain("terminal");
    expect(more).not.toContain("map");
    expect(more).toContain("history");
  });

  it("a session whose folder is gone gets only Delete", () => {
    const m = menu({ workspace_missing: true });
    expect(keys(m)).toEqual(["delete"]);
    expect(m.more).toEqual([]);
  });

  it("both hosts draw the same model", () => {
    expect(code("components/sidebar/SidebarRow.tsx")).toContain("model={sessionMenu(inst, ctx, {");
    expect(code("components/grid/Pane.tsx")).toContain("sessionMenu(inst, menuCtx, {");
    // The row's opener is an SVG ⋮ at its right end (a › read as
    // expand/collapse, a ⋯ glyph beside the name looked out of place).
    // The two openers have distinct accessible names (the row's names its session).
    expect(code("components/sidebar/SidebarRow.tsx")).toMatch(/aria-label=\{"Session menu for " \+ shown\}[\s\S]{0,700}<Icon name="more"/);
  });
});

describe("the pane header", () => {
  const pane = code("components/grid/Pane.tsx");
  it("says what the session was asked to do", () => {
    // The second line is the session's purpose, else its latest prompt —
    // the grey "Task:" row is gone.
    expect(pane).not.toContain('<span className="prompt-pin-label">Task:</span>');
    // The status line's sentence while it works (lib/tileState aboutLine):
    // the purpose, else the task headline, else the latest prompt, else the
    // task it was made with.
    const tileState = code("lib/tileState.ts");
    expect(tileState).toMatch(/clean\(inst\.purpose\) \|\|\s+clean\(inst\.task_headline\) \|\|\s+clean\(inst\.last_prompt\) \|\|/);
    expect(pane).toContain("<PaneStatus\n        status={status}");
    // The transcript's newest prompt, else the task it was created with —
    // the server's Instance.Task, the same on every browser.
    expect(pane).toContain("const createTask = firstLine(inst.task);");
    expect(pane).toContain("const task = inst.last_prompt || createTask || null;");
    // The rail row reads the server's task headline first (TaskLine), then
    // the same prompt → create-task fallback as the pane.
    expect(code("components/sidebar/TaskLine.tsx")).toContain(
      "inst.task_headline || inst.last_prompt || firstLine(inst.task)",
    );
    expect(code("components/sidebar/SidebarRow.tsx")).toContain("<TaskLine inst={inst} name={shown} />");
    expect(firstLine("\n  add a README section\nwith details")).toBe("add a README section");
    expect(firstLine(null)).toBe("");
  });

  it("has no Pause button — only ▶ Resume, on a paused session — and no Commit… with nothing to commit", () => {
    expect(pane).not.toContain("pane-pause");
    expect(pane).not.toContain("❚❚");
    // ▶ Resume is the paused placeholder's own button and ⋯'s first row
    // (SPEC §5.4 keeps the tile head to title · branch · chips · tabs · ⋯).
    expect(pane).not.toContain("pane-resume");
    expect(pane).toContain('<PausedBody key="paused" title={title} hidden={tab !== "agent"} />');
    // ...and none while a flight drives the session: its strip is the next step.
    expect(pane).toContain('flying || (ns && ns.label === "Commit…" && !hasUncommitted(inst)) ? null : ns');
  });
});

describe("surfaces in the URL hash", () => {
  it("names the four surfaces, and nothing else", () => {
    expect(hashFor("settings", "accounts")).toBe("#settings/accounts");
    // Incoming work reads #incoming since 1.0; #intake still lands (SPEC §14.1).
    expect(hashFor("intake", "tickets")).toBe("#incoming/tickets");
    expect(parseHash("#intake/tickets")).toEqual({ name: "intake", target: "tickets" });
    expect(parseHash("#incoming/tickets")).toEqual({ name: "intake", target: "tickets" });
    expect(hashFor("new-session", null)).toBe("#new");
    // Verify is a stop on the route, not a surface: an old #verify link is a
    // behaviors link (below).
    expect(hashFor("verify", null)).toBe("");
    expect(parseHash("#verify")).toBeNull();
    // Schedule (once Templates) is Incoming › Scheduled since T-055: the old
    // names and old links all land there.
    expect(hashFor("intake", "scheduled")).toBe("#incoming/scheduled");
    expect(hashFor("intake", "scheduled:new")).toBe("#incoming/scheduled");
    expect(hashFor("schedule", "new")).toBe("#incoming/scheduled");
    expect(hashFor("schedule", null)).toBe("#incoming/scheduled");
    expect(hashFor("templates", "new")).toBe("#incoming/scheduled");
    expect(parseHash("#templates")).toEqual({ name: "schedule", target: null });
    expect(parseHash("#schedule")).toEqual({ name: "schedule", target: null });
    expect(parseHash("#new/scheduled")).toEqual({ name: "intake", target: "scheduled" });
    expect(hashFor("commit", "x")).toBe("");
    expect(hashFor("palette", null)).toBe("");
    expect(parseHash("#settings/accounts")).toEqual({ name: "settings", target: "accounts" });
    expect(parseHash("#new")).toEqual({ name: "new-session", target: null });
    expect(parseHash("#nope")).toBeNull();
    expect(parseHash("")).toBeNull();
    // The retired Flights dialog is not a surface: its old links are routed
    // (flatTopBar.test.ts), never produced.
    expect(hashFor("flights", null)).toBe("");
    expect(parseHash("#flights/plans")).toBeNull();
  });

  it("Back closes a surface; closing it steps back over its entry; a link opens one", async () => {
    const listeners: Array<() => void> = [];
    const loc = { pathname: "/", search: "", hash: "#intake/prs" };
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
        back: () => {
          calls.push("back");
          loc.hash = "";
          listeners.forEach((f) => f());
        },
      },
      addEventListener: (_t: string, f: () => void) => void listeners.push(f),
      removeEventListener: () => {},
    } as unknown as Window;
    useUi.getState().closeDialog();
    const off = installSurfaceHash(win);
    // The old link opened Intake on its tab, without a new history entry: its
    // address is rewritten in place to the 1.0 name (SPEC §14.1).
    expect(useUi.getState().openDialog).toBe("intake");
    expect(useUi.getState().dialogTarget).toBe("prs");
    expect(calls).toEqual(["replace /#incoming/prs"]);
    calls.length = 0;
    // Closing it in the app puts back the view's own address (Terminals has
    // one since 1.0).
    useUi.getState().closeDialog();
    expect(calls).toEqual(["replace /#terminals"]);
    // Opening Settings pushes one entry; switching to Intake replaces it.
    useUi.getState().openDialogFor("settings", "accounts");
    useUi.getState().openDialogFor("intake", "tickets");
    expect(calls.slice(1)).toEqual(["push /#settings/accounts", "replace /#incoming/tickets"]);
    // Browser Back: the hash goes, the surface closes.
    loc.hash = "";
    listeners.forEach((f) => f());
    expect(useUi.getState().openDialog).toBeNull();
    // Open again, then close in the app: it steps back over its own entry.
    useUi.getState().openDialogFor("new-session");
    useUi.getState().closeDialog();
    await Promise.resolve();
    // (The fake back() fires popstate at once: landing, it says the view's
    // own address, #terminals.)
    expect(calls.slice(-3)).toEqual(["push /#new", "back", "replace /#terminals"]);
    expect(useUi.getState().openDialog).toBeNull();
    // Close and open the next surface in one tick (Scheduled → back to New):
    // a switch — the entry is replaced, never stepped back over. New's strip
    // still asks for "templates"; the store opens Incoming › Scheduled.
    useUi.getState().openDialogFor("templates", "new");
    expect(useUi.getState().openDialog).toBe("intake");
    useUi.getState().closeDialog();
    useUi.getState().openDialogFor("new-session");
    await Promise.resolve();
    expect(calls.slice(-2)).toEqual(["push /#incoming/scheduled", "replace /#new"]);
    expect(useUi.getState().openDialog).toBe("new-session");
    off();
  });

  it("is installed by App", () => {
    expect(code("App.tsx")).toContain("useEffect(() => installSurfaceHash(), []);");
  });

  it("an old #verify link lands on the behaviors in the Sky, and reads #behaviors", () => {
    for (const [hash, want] of [
      ["#verify", { next: true }],
      ["#verify/feature%2Fx", { branch: "feature/x" }],
    ] as const) {
      const loc: { pathname: string; search: string; hash: string } = { pathname: "/", search: "", hash };
      const calls: string[] = [];
      const win = {
        location: loc,
        history: {
          pushState: () => {},
          replaceState: (_d: unknown, _u: string, url: string) => {
            calls.push(url);
            loc.hash = url.includes("#") ? url.slice(url.indexOf("#")) : "";
          },
          back: () => {},
        },
        addEventListener: () => {},
        removeEventListener: () => {},
      } as unknown as Window;
      useUi.getState().closeDialog();
      useUi.getState().setView("grid");
      const off = installSurfaceHash(win);
      expect(useUi.getState().openDialog, hash).toBeNull();
      expect(useUi.getState().view, hash).toBe("sky");
      expect(useBehaviorsFocus.getState().request, hash).toMatchObject(want);
      expect(loc.hash, hash).toBe("#behaviors");
      off();
    }
  });

  it("anything that still opens the Verify dialog lands in the Sky instead", () => {
    useUi.getState().closeDialog();
    useUi.getState().setView("grid");
    const off = installVerifyRedirect();
    useUi.getState().openDialogFor("verify", "feature/y");
    expect(useUi.getState().openDialog).toBeNull();
    expect(useUi.getState().view).toBe("sky");
    expect(useBehaviorsFocus.getState().request).toMatchObject({ planId: "feature/y", title: "feature/y", branch: "feature/y" });
    useUi.getState().openDialogFor("verify");
    expect(useBehaviorsFocus.getState().request).toMatchObject({ next: true });
    off();
    expect(code("App.tsx")).toContain("useEffect(() => installVerifyRedirect(), []);");
    expect(code("App.tsx")).not.toContain("VerifyDialog");
  });
});

describe("shortcut text matches the real keymap", () => {
  it("New says Alt+N in a browser tab (Ctrl+N belongs to the browser)", () => {
    const inTab = shortcutLabels("new", (l) => !browserReserved(l));
    expect(inTab).toEqual(["Alt+N"]);
    expect(shortcutLabels("new")).toEqual(["Ctrl+N", "Alt+N"]);
    expect(shortcutLabels("intake")).toEqual(["Alt+I"]);
    expect(shortcutLabels("verify")).toEqual(["Alt+V"]);
    // The top box: Ctrl+P and its own Ctrl+Space (⌘K on a Mac, OD-62).
    expect(shortcutLabels("palette")).toEqual(["Ctrl+P", "Ctrl+Space"]);
    // The upper bar's tooltips read the live keymap, browser-reserved keys
    // left out (barKey), never a hand-typed key.
    const top = code("components/TopBar.tsx");
    expect(top).toContain('<Tooltip label="New session" kbd={barKey("new")}>');
    expect(top).toContain("return usableShortcuts(id, inBrowser)[0];");
    expect(top).not.toMatch(/\(Ctrl\+N\)/);
  });

  it("Esc closes the shortcuts sheet; it only reads, and changing keys is Settings › Keyboard's", () => {
    const sheet = code("components/palette/ShortcutsSheet.tsx");
    expect(sheet).toMatch(/if \(e\.key !== "Escape"\) return;[\s\S]{0,120}closeDialog\(\);/);
    expect(sheet).toMatch(/closeDialog\(\);\s*openSettings\("keyboard"\);[\s\S]{0,60}Change shortcuts…/);
    expect(sheet).not.toContain("Change keys");
    expect(sheet).not.toContain("setCapturing");
  });
});

describe("a quieter main screen", () => {
  it("draws one status mark per row: the icon, never a dot beside a chip", () => {
    // The 1.0 row (SPEC §5.2): the status icon says the state; no dot, no chip.
    const row = code("components/sidebar/SidebarRow.tsx");
    expect(row).toContain('<Icon name={status.icon} size={18} />');
    expect(row).not.toContain("dotShown");
    expect(row).not.toContain('className={"dot');
  });

  it("the Finish setting up chip goes once nothing counted is left, or once hidden (SPEC §5.2)", () => {
    expect(code("components/sidebar/Sidebar.tsx")).toContain("setupChip={<SetupChip />}");
    expect(code("components/setup/SetupChip.tsx")).toContain("if (!showFinish({ status, dismissed: f.hidden, worked: worked || workingNow })) return null;");
  });

  it("Verify's ways in say Behaviors, one way", () => {
    expect(code("components/TopBar.tsx")).not.toContain("VERIFY_BLURB");
    expect(code("components/palette/CommandPalette.tsx")).toContain('label: "Go to the next Verify stop that needs you"');
    expect(code("lib/keymap.ts")).toContain('"Go to the next Verify stop that needs you"');
  });

  it('"Agent" is the coding agent only: the assistant\'s file is its Instructions', () => {
    expect(code("components/sidebar/SidebarBars.tsx")).toMatch(/>\s*Instructions\s*<\/button>/);
    expect(code("components/grid/SpecialPane.tsx")).toMatch(/>\s*Instructions\s*<\/button>/);
  });

  it("the welcome tour is marked seen when it closes, not when it opens", () => {
    const tour = code("components/onboarding/WelcomeTour.tsx");
    // It opens only by hand now (the first-run card took the first launch).
    expect(tour).not.toMatch(/tourOpen:\s*true/);
    const opened = tour.slice(tour.indexOf("if (open) setWasOpen(true);"), tour.indexOf("else if (wasOpen)"));
    expect(opened).not.toContain("markWelcomeTourSeen");
    expect(tour).toMatch(/else if \(wasOpen\)[\s\S]{0,120}markWelcomeTourSeen\(\)/);
  });
});
