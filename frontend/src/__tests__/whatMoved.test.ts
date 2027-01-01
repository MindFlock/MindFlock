/** What moved (SPEC §14.4; T-130 + T-185 share it): who sees it, once, never
 * over a question that waits, its eight rows in the spec's words, Help
 * reopening it, and its wiring. */

import { describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

const posted: unknown[] = [];
vi.mock("../api/client", () => ({ api: vi.fn(async (_p: string, o?: { json?: unknown }) => (o?.json && posted.push(o.json), {})) }));

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});

const wm = await import("../lib/whatMoved");
const { useUi } = await import("../state/store");
const { useWhatsNew, WHATS_NEW_PREF } = await import("../components/whatsNew/seen");
const { openWhatsNew, updatedFrom0x } = await import("../components/whatsNew/open");
const { closeWhatMoved } = await import("../components/onboarding/WhatMoved");
const { newcomerSeen } = await import("../components/onboarding/WelcomeTour");
const { KEYMAP } = await import("../lib/keymap");

const plan = (o: Partial<Parameters<typeof wm.planWhatMoved>[0]>) =>
  wm.planWhatMoved({ seen: null, onboarded: true, toursSeen: [], release: true, ...o });

describe("who sees it", () => {
  it("somebody who used 0.x: their 0.x What's new seen (updater-0.24), past first run", () => {
    expect(plan({ seen: "0.24.0" })).toBe("show");
    expect(plan({ seen: "0.11.2" })).toBe("show");
    // Even on a source tree: the seen version says 0.x on its own.
    expect(plan({ seen: "0.24.0", release: false })).toBe("show");
    // Not past first run on this server yet: decide again when it is.
    expect(plan({ seen: "0.24.0", onboarded: false })).toBe("wait");
  });

  it("a 0.x from before What's new: past first run, nothing seen, on a release", () => {
    expect(plan({ seen: null })).toBe("show");
    expect(plan({ seen: null, release: false })).toBe("none");
  });

  it("never a new install, nor a 1.x user", () => {
    expect(plan({ seen: null, onboarded: false })).toBe("none");
    expect(plan({ seen: "1.0.0" })).toBe("none");
    expect(plan({ seen: "1.2.0" })).toBe("none");
  });

  it("once: shown here or on another device (the synced mark) is never again", () => {
    expect(plan({ seen: "0.24.0", toursSeen: ["welcome", wm.MOVED_MARK] })).toBe("none");
  });

  it("the 1.0 UI never records a 0.x seen version, so a new install never reads as an update", () => {
    expect(wm.seenFloor("0.24.0", null)).toBe("1.0.0");
    expect(wm.seenFloor("0.24.0", "0.24.0")).toBe("1.0.0");
    expect(wm.seenFloor("1.1.0", "0.24.0")).toBe("1.1.0");
    expect(wm.seenFloor(null, "1.2.0")).toBe("1.2.0");
    expect(wm.seenFloor("", null)).toBe("1.0.0");
    // The first run's settle (FirstRunGate) and What's new's fresh-install
    // mark both go through the floor.
    expect(newcomerSeen("0.24.0", null)).toBe("1.0.0");
    expect(plan({ seen: newcomerSeen("0.24.0", null) })).toBe("none");
    expect(code("components/whatsNew/WhatsNew.tsx")).toContain("const mark = seenFloor(plan.markSeen, seen);");
  });
});

describe("when it opens: never over a question that waits", () => {
  const free = { otherOpen: false, whatsNewOpen: false, deciding: false, listLoaded: true, questionUp: false };
  it("opens on a free screen", () => {
    expect(wm.movedMayOpen(free)).toBe(true);
  });
  it("waits for the corner card's question, Needs you, What's new, a dialog or menu, and the list of what waits", () => {
    expect(wm.movedMayOpen({ ...free, questionUp: true })).toBe(false);
    expect(wm.movedMayOpen({ ...free, deciding: true })).toBe(false);
    expect(wm.movedMayOpen({ ...free, whatsNewOpen: true })).toBe(false);
    expect(wm.movedMayOpen({ ...free, otherOpen: true })).toBe(false);
    expect(wm.movedMayOpen({ ...free, listLoaded: false })).toBe(false);
  });
  it("the component reads the corner card and the ask dialog through those holds", () => {
    const src = code("components/onboarding/WhatMoved.tsx");
    expect(src).toContain("questionUp: cornerCard.up(),");
    expect(src).toContain("otherOpen: !!dialog || touring || overlayOpen(),");
    expect(src).toContain('const deciding = useUi((s) => s.view === "decisions");');
  });
});

describe("what it says (SPEC §14.4 is the authority: eight rows)", () => {
  it("title, line and buttons", () => {
    expect(wm.WHAT_MOVED_TITLE).toBe("MindFlock 1.0: what moved");
    expect(wm.SHOW_ME).toBe("Show me");
    expect(wm.GOT_IT).toBe("Got it");
  });

  it("the eight rows, in the spec's order and words, each with its own icon", () => {
    expect(wm.MOVED_ROWS.map((r) => r.text)).toEqual([
      "Usage and your computers are at the bottom right; the branch, route and ports of the session you're on sit at the bottom left",
      "The Overview is now Routes › Canvas; pick routes from New and from each tile",
      "Decisions is now Needs you: one list of everything that waits on you, and every card says what its buttons do",
      "The Router is the box at the top (Ctrl+Space) and the New box: write several things at once, or put @name in front to send to a session",
      "Ideas are a section of Your list and wait until you start one; Schedule sits beside Incoming work on the Incoming page",
      "The Map's facts are on the Diff tab and on cards (who else changed a file); its tree picture is in Settings › Experimental",
      "Settings is a page; search finds every setting",
      "Your shortcuts still work; Y no longer presses a button that pushes or opens a PR",
    ]);
    expect(new Set(wm.MOVED_ROWS.map((r) => r.icon)).size).toBe(8);
    expect(wm.rowText(wm.MOVED_ROWS[3], true)).toContain("(⌘K)");
  });

  it("the ideas line, only for an updater whose ideas still start by themselves", async () => {
    const { movedLine, AUTO_KEPT_LINE } = await import("../components/ideas/ideaWords");
    expect(AUTO_KEPT_LINE).toBe("Your ideas still start by themselves. Turn that off in Your list.");
    expect(movedLine({ auto_kept: true, settings: { auto: true } } as never)).toBe(AUTO_KEPT_LINE);
    expect(movedLine({ auto_kept: false, settings: { auto: true } } as never)).toBe("");
    expect(code("components/onboarding/WhatMoved.tsx")).toContain("const kept = movedLine(ideas.data);");
  });

  it("the tidy line, only for an install whose tidy removed by itself before 1.0", () => {
    expect(wm.TIDY_OFF_LINE).toBe(
      "Nothing is removed by itself any more: automatic tidy is off. Left over lists each folder with its size and why it is safe; one press removes it",
    );
    expect(code("components/onboarding/WhatMoved.tsx")).toContain(
      'if (config?.tidy_switched_off) out.push({ icon: "trash", text: TIDY_OFF_LINE });',
    );
  });

  it("a saved key whose action is gone (Steer) gets a line; every 0.24 action is still known", () => {
    const known = new Set(KEYMAP.map((e) => e.id).filter((x): x is string => !!x));
    expect(wm.droppedKeyIds({ keys: { new: [{ key: "n", alt: true, shift: true }], decisions: [] }, chords: {} }, known)).toEqual([]);
    const gone = wm.droppedKeyIds({ keys: { steer: [{ key: "s", alt: true }], new: [] } }, known);
    expect(gone).toEqual(["steer"]);
    expect(wm.droppedKeysLine(gone)).toBe("Your own key for Steer does nothing now: Steer is S on a card in Needs you now.");
    expect(wm.droppedKeysLine([])).toBe("");
    expect(wm.droppedKeyIds(null, known)).toEqual([]);
  });

  it("Show me pulses the three places once: usage, your computers, the session side", () => {
    expect(wm.SHOW_ME_TARGETS).toEqual([
      '.mf-bar--bottom [data-bar-item="bottom.usage"]',
      '.mf-bar--bottom [data-bar-item="bottom.computer"]',
      '.mf-bar--bottom .mf-bar-zone[data-zone="left"]',
    ]);
    const css = code("components/onboarding/WhatMoved.css");
    expect(css).toContain("animation: wm-pulse 1.6s ease-out 1;");
    expect(css).toContain("prefers-reduced-motion");
  });
});

describe("closing records it; Help reopens it", () => {
  it("any exit marks it seen (the floor, and the synced mark), and Help's What's new then opens What moved", () => {
    posted.length = 0;
    storage.clear();
    useUi.setState({ toursSeen: ["welcome"] });
    useWhatsNew.setState({ running: "0.24.0", seen: "0.24.0", moved: "shown", shown: null });
    closeWhatMoved();
    expect(useWhatsNew.getState().moved).toBe("done");
    expect(useWhatsNew.getState().seen).toBe("1.0.0");
    expect(posted).toContainEqual({ [WHATS_NEW_PREF]: "1.0.0" });
    expect(useUi.getState().toursSeen).toEqual(["welcome", wm.MOVED_MARK]);
    expect(JSON.parse(storage.get("mf_tours_seen") || "[]")).toEqual(["welcome", wm.MOVED_MARK]);
    // The next page load: nothing pops.
    expect(plan({ seen: "1.0.0", toursSeen: useUi.getState().toursSeen })).toBe("none");
    // Help › What's new (and the logo, and the palette) reopen What moved.
    expect(updatedFrom0x()).toBe(true);
    openWhatsNew();
    expect(useWhatsNew.getState().moved).toBe("shown");
    expect(useWhatsNew.getState().shown).toBeNull();
  });

  it("for anybody else, Help's What's new is What's new", () => {
    useUi.setState({ toursSeen: [] });
    useWhatsNew.setState({ running: "0.24.0", seen: "1.0.0", moved: "none", shown: null });
    expect(updatedFrom0x()).toBe(false);
    openWhatsNew();
    expect(useWhatsNew.getState().moved).toBe("none");
    expect(useWhatsNew.getState().shown?.length).toBeGreaterThan(0);
    useWhatsNew.getState().close();
  });

  it("once a release after 1.0 has notes, What's new shows them again, updater or not", () => {
    const at = (version: string) => [{ version }];
    expect(wm.movedIsTheNews(true, at("0.24.0"))).toBe(true);
    expect(wm.movedIsTheNews(true, at("1.0.3"))).toBe(true);
    expect(wm.movedIsTheNews(true, [])).toBe(true);
    expect(wm.movedIsTheNews(true, [...at("1.1.0"), ...at("1.0.0")])).toBe(false);
    expect(wm.movedIsTheNews(true, at("2.0.0"))).toBe(false);
    expect(wm.movedIsTheNews(false, at("0.24.0"))).toBe(false);
  });

  it("Help's row, the logo and the palette all go through openWhatsNew", () => {
    expect(code("components/help/HelpMenu.tsx")).toContain("whatsNew: () => openWhatsNew(),");
    expect(code("components/TopBar.tsx")).toContain("openWhatsNew");
  });
});

describe("the wiring", () => {
  it("What's new hands its turn to What moved for an updater, before its own plan", () => {
    const src = code("components/whatsNew/WhatsNew.tsx");
    const moved = src.indexOf("const moved = planWhatMoved(");
    expect(moved).toBeGreaterThan(0);
    expect(moved).toBeLessThan(src.indexOf("const plan = planWhatsNew("));
    expect(src).toContain('useWhatsNew.setState({ auto: "done", moved: "due" });');
  });

  it("App mounts it once, after the corner card (whose flag it reads)", () => {
    const app = code("App.tsx");
    expect(app.split("<WhatMoved />").length - 1).toBe(1);
    expect(app.indexOf("<CornerCard />")).toBeLessThan(app.indexOf("<WhatMoved />"));
  });

  it("one ui/Dialog M: the verb is Got it, Show me the quiet link, no Cancel", () => {
    const src = code("components/onboarding/WhatMoved.tsx");
    expect(src).toContain('size="M"');
    expect(src).toContain("verb={{ label: GOT_IT, onRun: closeWhatMoved }}");
    expect(src).toContain("quiet={{ label: SHOW_ME, onClick: showMe }}");
    expect(src).toContain("noCancel");
    expect(src).toContain("onCancel={closeWhatMoved}");
  });
});

describe("T-185: one less thing in the bar, and the old doors", () => {
  it("the upper bar, left to right: logo, sidebar, + New, the top box with the mic inside, bell, ⋯, Help, Settings, window buttons", () => {
    const bar = code("components/TopBar.tsx");
    const at = (s: string) => {
      const i = bar.indexOf(s);
      expect(i, s).toBeGreaterThan(0);
      return i;
    };
    const order = [
      'id="brand-logo-btn"',
      'id="sidebar-toggle"',
      'id="new-btn"',
      "<TopBoxSlot showMic={showMic} />",
      "<NotificationsBell />",
      "<MoreMenu light={light} />",
      "{showHelp && <HelpMenu />}",
      'id="settings-btn"',
      "<WindowControls />",
    ].map(at);
    expect([...order].sort((a, b) => a - b)).toEqual(order);
    // The mic is drawn inside the top box's own slot (#tb-box), after its button.
    expect(bar).toContain("<TopBoxField after={showMic ? <TopBarMic /> : undefined} />");
    const box = code("components/omnibox/TopBox.tsx");
    expect(box.indexOf('id="tb-box"')).toBeLessThan(box.indexOf("{after}"));
  });

  it("one-click Scheduled and Ideas are only Layout switches that start off (SPEC §12.0, T12/T13)", async () => {
    const bar = code("components/TopBar.tsx");
    expect(bar).toContain("{showScheduled && <ScheduledItem />}");
    expect(bar).toContain("{showIdeas && <IdeasItem />}");
    const items = code("components/bars/items/optional/OptionalBarItems.tsx");
    for (const id of ["SCHEDULED_ITEM_ID", "IDEAS_ITEM_ID"]) {
      expect(items).toMatch(new RegExp("id: " + id + ",[^}]*defaultShown: false,"));
    }
  });

  it("⋯ More has no Router, Ideas, Schedule or Your list row (its labels: viewToggle.test.ts)", () => {
    const bar = code("components/TopBar.tsx");
    const more = bar.slice(bar.indexOf("export function moreEntries("), bar.indexOf("function MoreMenu("));
    expect(more).not.toMatch(/"(Router|Ideas|Schedule|Your list)"/);
    expect(bar).not.toContain('row("schedule"');
    expect(bar).not.toContain('openDialogFor("schedule")');
  });

  it("the shortcut sheet names no 0.x door: Alt+P and Alt+S are said as where they land now", () => {
    const rows = KEYMAP.filter((e) => e.help).map((e) => e.help![2]);
    expect(rows.filter((t) => /^(Router|Ideas|Schedule)\b/.test(t))).toEqual([]);
    expect(rows.filter((t) => /\b(Decisions|the Overview)\b/.test(t))).toEqual([]);
    const byId = (id: string) => KEYMAP.find((e) => e.id === id)!.help![2];
    expect(byId("router")).toBe("The top box, to tell your agents anything");
    expect(byId("schedule")).toBe("Incoming › Scheduled — everything on a timer");
    expect(byId("todo")).toBe("Your list — your own to-dos, notes and ideas (in Needs you)");
  });

  it("Your list and Your answers are pages of Needs you, in the lower bar's middle", () => {
    const lb = code("components/LowerBar.tsx");
    expect(lb).toContain("lower.needsyou.pages");
    expect(lb).toContain('id="lb-yourlist"');
    expect(lb).toContain('id="lb-answers"');
  });
});
