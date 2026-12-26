/** UI sweep round 3, package R3: the sidebar's bars, filter and run groups,
 * and the "?" sheet.
 *
 * - `/` opens the session finder (the filter box it once focused is gone).
 * - The "?" sheet takes focus, its rebindable rows are keyboard buttons,
 *   Restore defaults has an Undo, ↺ says what it did, Talk shows Alt+Space.
 * - The GitHub PRs / issues bars match the Tickets bar (switch label,
 *   aria-label, red dot) and Customize uses their names.
 * - A team-run header folds from the keyboard; its ⋯ menu takes ↑ / ↓.
 * - The guest bar rests while hidden; a failed Kill is an error card. */

import { afterEach, describe, expect, it } from "vitest";
import { has, normCode, fn } from "./sourceText";
import {
  CHORDS,
  KEYMAP,
  getKeyOverride,
  installKeymap,
  keyOverridesSnapshot,
  resetAllOverrides,
  restoreKeyOverrides,
  setChordKey,
  setKeyCombos,
  chordKeyFor,
} from "../lib/keymap";
import { useUi } from "../state/store";
import { resetPaletteScope, usePaletteScope } from "../lib/sessionFinder";
import { SIDEBAR_BARS } from "../components/sidebar/barDefs";

afterEach(() => resetAllOverrides());

const g = globalThis as Record<string, unknown>;

/** Run `body` with a stand-in document whose focus is `active`. */
function withDoc<T>(active: unknown, body: () => T): T {
  const had = "document" in g;
  const prev = g.document;
  g.document = {
    activeElement: active,
    getElementById: () => null,
    addEventListener() {},
    removeEventListener() {},
  };
  try {
    return body();
  } finally {
    if (had) g.document = prev;
    else delete g.document;
  }
}

const el = (tagName: string, inMap = false) => ({
  tagName,
  isContentEditable: false,
  closest: (sel: string) => (inMap && sel === ".cm-root" ? {} : null),
});

describe("/ opens the session finder", () => {
  const slash = KEYMAP.find((e) => e.id === "filter")!;

  it("fires from the page and opens the palette as the finder — the host is not asked", () => {
    expect(withDoc(el("BODY"), () => slash.when!())).toBe(true);
    useUi.getState().closeDialog();
    resetPaletteScope();
    const calls: string[] = [];
    const host = new Proxy({} as Parameters<typeof installKeymap>[0], {
      get: (_t, name) => () => void calls.push(String(name)),
    });
    withDoc(el("BODY"), () => {
      const off = installKeymap(host);
      try {
        slash.run({} as KeyboardEvent);
      } finally {
        off();
      }
    });
    expect(calls).toEqual([]);
    expect(useUi.getState().openDialog).toBe("palette");
    expect(usePaletteScope.getState().scope).toBe("sessions");
    useUi.getState().closeDialog();
    resetPaletteScope();
  });

  it("still stays out of text fields and a Map tab's own find box", () => {
    expect(withDoc(el("INPUT"), () => slash.when!())).toBe(false);
    expect(withDoc(el("DIV", true), () => slash.when!())).toBe(false);
    expect(normCode("lib/keymap.ts")).not.toContain('getElementById("sidebar-search")');
  });
});

describe('the "?" sheet', () => {
  const SHEET = normCode("components/palette/ShortcutsSheet.tsx");

  it("takes focus when it opens", () => {
    expect(has(SHEET, "if (open) cardRef.current?.focus();")).toBe(true);
    expect(has(SHEET, '<div className="shortcuts-card" ref={cardRef} tabIndex={-1}')).toBe(true);
  });

  // Changing keys moved to Settings › Keyboard (T-070); the sheet only reads.
  const EDITOR = normCode("components/settings/screens/Keyboard.tsx");

  it("makes a row's keys a real button in Settings › Keyboard: Tab reaches it, Enter or Space starts recording", () => {
    expect(has(EDITOR, '<button type="button" className={"kb-keys" + (isCapturing ? " capturing" : "")}')).toBe(true);
    expect(has(EDITOR, 'onClick={() => setCapturing(isCapturing ? null : { meta, mode: "set" })}')).toBe(true);
    // + and ↺ are buttons of their own beside it, so a key on them is theirs.
    expect(has(EDITOR, 'className="shortcut-add"')).toBe(true);
    expect(has(EDITOR, 'className="shortcut-reset"')).toBe(true);
    expect(has(normCode("components/settings/screens/Keyboard.css"), ".kb-keys:focus-visible")).toBe(true);
    expect(has(SHEET, 'role={meta ? "button" : undefined}')).toBe(false);
  });

  it("Reset all keeps a copy and offers Undo; ↺ says what it restored", () => {
    expect(has(EDITOR, "const saved = keyOverridesSnapshot(); resetAllOverrides();")).toBe(true);
    expect(has(EDITOR, 'toast("Restored the default shortcuts", { action: { label: "Undo", onClick: () => restoreKeyOverrides(saved) }')).toBe(true);
    expect(has(EDITOR, '"Restored the default for " + (meta.kind === "chord" ? CHORDS[meta.id].desc : label)')).toBe(true);
    expect(EDITOR).not.toContain("Shortcuts restored to defaults");
  });

  it("the Undo puts every custom key and chord back", () => {
    setKeyCombos("palette", [{ key: "j", mod: true }]);
    const chord = Object.keys(CHORDS)[0];
    setChordKey(chord, "9");
    const saved = keyOverridesSnapshot();
    resetAllOverrides();
    expect(getKeyOverride("palette")).toBeUndefined();
    expect(chordKeyFor(chord)).toBe(chord);
    restoreKeyOverrides(saved);
    expect(getKeyOverride("palette")).toEqual([{ key: "j", mod: true }]);
    expect(chordKeyFor(chord)).toBe("9");
    // A copy, not the live object: a later change doesn't rewrite the snapshot.
    setKeyCombos("palette", [{ key: "q", mod: true }]);
    expect(saved.keys.palette).toEqual([{ key: "j", mod: true }]);
  });

  it("the Talk row names Alt+Space, which a browser tab leaves to the page", () => {
    expect(KEYMAP.find((e) => e.id === "talk")!.help![1]).toBe("Ctrl+T / Alt+Space");
  });
});

describe("the GitHub bars match the Tickets bar", () => {
  for (const [file, short] of [
    ["components/sidebar/PrReviewBar.tsx", "Auto-address"],
    ["components/sidebar/GitIssueBar.tsx", "Auto-start"],
  ] as const) {
    it(file + ": a named switch and a red dot on a network problem", () => {
      const c = normCode(file);
      expect(has(c, `<span className="dc-sw-label">${short}</span>`)).toBe(true);
      expect(has(c, "aria-label={toggleLabel}")).toBe(true);
      expect(has(c, '(netIssue ? "dc-error" : active ? "on" : !on ? "off" : "idle")')).toBe(true);
      expect(has(c, '? "Connection problems — see Settings → System logs" : "No network connection"')).toBe(true);
    });
  }

  it("the shared hook reads offline and the pipeline's net_error", () => {
    const hook = normCode("components/sidebar/useGithubToggleBar.ts");
    expect(has(hook, "const netIssue = !online || !!ingestion?.net_error;")).toBe(true);
    expect(has(hook, "useSyncExternalStore(subscribeOnline, () => navigator.onLine)")).toBe(true);
  });

  it("Customize → Sidebar calls them what the bars and Intake call them", () => {
    const label = (k: string) => SIDEBAR_BARS.find((b) => b.key === k)?.label;
    expect(label("pr-review")).toBe("GitHub PRs");
    expect(label("issue-handling")).toBe("GitHub issues");
  });
});

describe("a team-run header works from the keyboard", () => {
  const RGH = "components/sidebar/RunGroupHeader.tsx";

  it("its caret and name are a real fold button", () => {
    const head = fn(RGH, "RunGroupHeader");
    expect(has(head, '<button type="button" className="dev-toggle" aria-expanded={!group.collapsed}>')).toBe(true);
    expect(has(head, 'aria-expanded={!!menu}')).toBe(true);
    // The ⋯ shows while anything in the header has focus, so Tab can reach it.
    expect(has(normCode("components/sidebar/RunGroup.css"), ".run-group-head:focus-within .rg-more")).toBe(true);
  });

  it("focus can go back to the ⋯ when its menu or dialog closes: it is folded to no width, never display: none", () => {
    // A hidden ⋯ cannot take focus, so Pause, Esc or Keep going sent focus
    // to the grid (seen in the third pass: focus on "Terminals").
    const css = normCode("components/sidebar/RunGroup.css");
    const rest = css.split(".run-group-head .rg-more {")[1].split("}")[0];
    expect(rest).not.toMatch(/display:\s*none/);
    expect(rest).toMatch(/width: 0; padding: 0; overflow: hidden;/);
  });

  it("its menu is a ui/Menu: it focuses a row on open, walks them with ↑ / ↓ and gives focus back on Esc", () => {
    const menu = fn(RGH, "RunGroupMenu");
    expect(has(menu, "<Menu")).toBe(true);
    expect(has(menu, "anchor={{ ref: anchor }}")).toBe(true);
    // ↓ / ↑ on the ⋯ open it too, as every ui/Menu trigger does.
    expect(has(fn(RGH, "RunGroupHeader"), 'if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;')).toBe(true);
  });

  it("Cancel… asks in a ui/Confirm whose safe answer is Keep going", () => {
    expect(has(fn(RGH, "CancelRunConfirm"), 'keepLabel="Keep going"')).toBe(true);
  });
});

describe("the guest links item (bottom bar)", () => {
  const BAR = normCode("components/sidebar/PeopleGroups.tsx");

  it("rests while the window is hidden and catches up when shown", () => {
    expect(has(BAR, "const stop = pollWhileVisible(() => void tick(), POLL_MS);")).toBe(true);
    expect(BAR).not.toContain("setInterval(");
  });

  it("shows a failed End all as an error card", () => {
    expect(has(BAR, 'errorPop("End guest links failed", errMsg(e));')).toBe(true);
    expect(BAR).not.toContain("e instanceof Error ? e.message");
  });
});
