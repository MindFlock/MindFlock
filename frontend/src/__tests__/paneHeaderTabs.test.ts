/** The pane header after "drop the pause button, bring Terminal and Map back,
 * and copy the entire channel" (owner, 2026-10-14):
 *
 *  - Terminal and Map no longer fold into ⋯ whenever the header was
 *    "compact" (`calm || paneNarrow`), which hid them even in a 1500px-wide
 *    pane during the calm first hour. Since Customize → Pane header, the
 *    person's choice decides (Terminal on by default, and Map too since 0.10);
 *    a header too narrow for the words draws the tabs as icons instead.
 *  - No ❚❚ Pause button and no Pause in the ⋯ menus; ▶ Resume only on a
 *    paused session. The palette, `mindflock pause` and the API still pause.
 *  - A copy-whole-history button in the header (and ⋯ → Copy entire history),
 *    sharing the History overlay's loader (lib/paneHistory). */

import { afterEach, describe, expect, it, vi } from "vitest";
import { code, CSS } from "./sourceText";
import type { Instance } from "../api/types";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});

const toast = vi.fn();
vi.mock("../lib/toast", () => ({ toast: (...a: unknown[]) => toast(...a) }));
const copyText = vi.fn();
vi.mock("../lib/clipboard", () => ({ copyText: (t: string) => copyText(t) }));
vi.mock("../lib/terminals", () => ({ peekTerm: () => undefined }));

const { sessionMenu } = await import("../lib/sessionMenu");
const { actionCtx, SESSION_ACTIONS } = await import("../lib/sessionActionTable");
const { copyPaneHistory, fetchPaneHistory } = await import("../lib/paneHistory");

const caps = { git: true, tailscale: true, ticketing: true, github: true };
const menu = (o: Partial<Instance> = {}, opts = {}) => {
  const inst = { title: "s", status: "ready", branch: "me/b", folder: "/w/s", ...o } as Instance;
  return sessionMenu(inst, actionCtx("s", { inst, caps }), opts);
};
const allKeys = (m: ReturnType<typeof menu>) => [...m.groups.flatMap((g) => g.items.map((i) => i.key)), ...m.more.map((i) => i.key)];

const pane = code("components/grid/Pane.tsx");

describe("Terminal and Map hang off the person's choice, never `compact`", () => {
  // Since Customize → Pane header (paneHeaderCustomize.test.ts) the header
  // draws lib/paneHeader's items: Terminal is a default tab, Map is one
  // switch away, and neither folds for a narrow pane.
  it("no `compact` (calm first hour or a narrow pane) decides a tab", () => {
    expect(pane).not.toMatch(/\bcompact\b/);
    expect(pane).not.toContain("paneNarrow");
    expect(pane).toContain("const headerAll = headerItems(paneHeader, {");
    // The default header draws Queue and Route only when they hold
    // something (or are the open tab), and Map while Settings › Experimental ›
    // Code tree is on (OD-82); the rest wait in ⋯. A customized header keeps
    // exactly the person's choice.
    expect(pane).toContain(
      'id === "queue" ? queueBusy : id === "map" ? codeTree : id === "flight" ? !!inst.flight : true;',
    );
    expect(pane).toContain("? { ...headerAll, tabs: headerAll.tabs.filter((id) => id === tab || tabHasState(id)) }");
    // The tile head (grid/PaneHead) draws the tablist the pane describes.
    expect(code("components/grid/PaneHead.tsx")).toContain(
      '<div className="tile-tabs" data-tour="pane-tabs" role="tablist" aria-label="Session views" onKeyDown={tabArrowKey}>'
    );
    expect(pane).toContain("tabs={items.tabs.map((id) => tabDefs[id])}");
    // The pane hands its drawn tabs to its ⋯ as visible, so the menu doesn't repeat them.
    expect(pane).toContain("const visibleTabs: string[] = items.tabs;");
  });

  it("every tab names itself while it fits; the tabs you are not on drop their word first (SPEC §5.4)", () => {
    // The agent tab is the agent's own logo and name ("Claude"); the others
    // are glyphs of the set (TAB_ICON; grid/TabIcon is retired, T-026).
    expect(pane).toContain('icon: <AgentLogo agent={inst.provider || inst.program || ""} size={14} decorative />,');
    expect(pane).toContain("label: agentWord,");
    for (const t of ["shell", "diff", "map", "queue", "flight", "thread"])
      expect(pane).toContain(`icon: <Icon name={TAB_ICON.${t}} size={14} />,`);
    for (const w of ["Shell", "Map", "Queue", "Route"]) expect(pane).toContain(`label: "${w}",`);
    expect(pane).toContain("label: diffWords.label,");
    expect(pane).toContain('label: "Team " + family.children.length,');
    const css = CSS["components/grid/PaneHead.css"];
    // Every word while the head has room…
    expect(css).toMatch(/\.pane-head\.tile-head \.tile-tab \.tab-label \{\s*display: inline;/);
    // …the tabs you are not on drop theirs first, then all of them; the
    // aria-label (the word) still names each one for screen readers.
    expect(css).toMatch(
      /\.pane-head\.tile-head\.head-tight \.tile-tab:not\(\.active\) \.tab-label,[^{]*\.pane-head\.tile-head\.head-icons \.tile-tab \.tab-label \{\s*display: none;/,
    );
    expect(code("components/grid/PaneHead.tsx")).toContain("aria-label={t.ariaLabel ?? t.label}");
    // The tab you are on: its word in --text and a 2 px --text underline;
    // never the accent (that underline is the lower bar's alone).
    expect(css).toMatch(/\.pane-head\.tile-head \.tile-tab\.active \{\s*color: var\(--text\);\s*box-shadow: inset 0 -2px 0 var\(--text\);/);
    expect(css.replace(/outline: 2px solid var\(--accent\)/, "")).not.toContain("--accent");
  });

  it("the pane ⋯ menu leaves the header's tabs to the header; the row menu keeps them", () => {
    const paneMenu = allKeys(menu({}, { visibleTabs: ["shell", "diff", "map"] }));
    expect(paneMenu).not.toContain("terminal");
    expect(paneMenu).not.toContain("diff");
    expect(paneMenu).not.toContain("map");
    const rowMenu = allKeys(menu());
    expect(rowMenu).toContain("terminal");
    expect(rowMenu).toContain("diff");
    expect(rowMenu).toContain("map");
  });
});

describe("no Pause button in the header; Pause and Resume in the menus", () => {
  it("the header has no Pause, and ▶ Resume only when Resume applies", () => {
    expect(pane).not.toContain("pane-pause");
    expect(pane).not.toContain('"Pause session"');
    // SPEC §5.4: the tile head holds no ▶ Resume either; a paused session's
    // Agent tab is its placeholder with its own Resume, and ⋯ starts with it.
    expect(pane).not.toContain("pane-resume");
    expect(code("lib/paneHeader.ts")).toContain('if (resume) push(row(resume, x, "Resume"));');
    // The paused placeholder (with its own Resume) is still the Agent tab.
    expect(pane).toContain('<PausedBody key="paused" title={title} hidden={tab !== "agent"} />');
  });

  it("the ⋯ menus offer Pause on a running session; a paused one gets Resume", () => {
    expect(allKeys(menu())).toContain("pause");
    expect(allKeys(menu({}, { visibleTabs: ["shell", "map"] }))).toContain("pause");
    expect(allKeys(menu())).not.toContain("resume");
    expect(allKeys(menu({ status: "paused" }))).toContain("resume");
    expect(allKeys(menu({ status: "paused" }))).not.toContain("pause");
    expect(allKeys(menu({ peer_share: true } as Partial<Instance>))).not.toContain("pause");
  });

  it("pausing still exists: the table, the palette", () => {
    expect(SESSION_ACTIONS.pause.label).toBe("Pause session");
    const pal = code("components/palette/CommandPalette.tsx");
    const list = pal.slice(pal.indexOf("const PALETTE_ACTIONS"), pal.indexOf("];", pal.indexOf("const PALETTE_ACTIONS")));
    expect(list).toContain('"pause"');
    expect(list).toContain('"resume"');
  });
});

describe("copy the entire history", () => {
  afterEach(() => {
    toast.mockReset();
    copyText.mockReset();
    vi.unstubAllGlobals();
    vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {} });
  });
  const serve = (status: number, body: string) => {
    const fetch = vi.fn(async (_url: string) => new Response(body, { status }));
    vi.stubGlobal("fetch", fetch);
    return fetch;
  };

  it("a header button copies the ACTIVE terminal tab, disabled on tabs with no terminal", () => {
    expect(pane).toContain('const termTab: "agent" | "shell" | null = tab === "agent" || tab === "shell" ? tab : null;');
    expect(pane).toContain("if (termTab) void copyPaneHistory(title, termTab);");
    const btn = pane.slice(pane.indexOf('className="act copy-history"'), pane.indexOf("</button>", pane.indexOf('className="act copy-history"')));
    expect(btn).toContain("disabled={!termTab}");
    expect(btn).toContain('aria-label="Copy this pane\'s whole history"');
    expect(btn).toContain("copyHistory();");
    // A default button: the person's choice decides, not a calm/narrow fold.
    const before = pane.slice(pane.indexOf('className="act copy-history"') - 300, pane.indexOf('className="act copy-history"'));
    expect(before).not.toMatch(/!compact && \(\s*<button\s*$/);
    expect(before).toContain("copy: (");
  });

  it("the pane ⋯ offers Copy entire history only on a terminal tab", () => {
    const run = vi.fn();
    const m = menu({}, { visibleTabs: ["shell", "map"], onCopyHistory: run });
    const item = m.more.find((i) => i.key === "copy-history")!;
    expect(item.label).toBe("Copy entire history");
    item.run();
    expect(run).toHaveBeenCalledOnce();
    expect(allKeys(menu({}, { visibleTabs: ["shell", "map"] }))).not.toContain("copy-history");
    expect(pane).toContain("onCopyHistory: termTab ? copyHistory : undefined,");
  });

  it("one loader: the overlay's Copy all and the header share lib/paneHistory", () => {
    const ov = code("components/grid/HistoryOverlay.tsx");
    expect(ov).toContain("const fetchHistory = fetchPaneHistory;");
    expect(ov).toContain("const copyAll = () => void copyPaneHistory(title, pane, text);");
    expect(ov).not.toContain("/history?pane=");
    expect(pane).not.toContain("/history?pane=");
  });

  it("fetches the pane's history and toasts what it copied", async () => {
    const fetch = serve(200, "one\ntwo\n");
    copyText.mockResolvedValue(true);
    expect(await copyPaneHistory("a b", "shell")).toBe(true);
    expect(fetch.mock.calls[0][0]).toBe("/api/instances/a%20b/history?pane=shell");
    expect(copyText).toHaveBeenCalledWith("one\ntwo\n");
    expect(toast).toHaveBeenCalledWith("Copied full shell history (8 chars)");
  });

  it("says when there is nothing, when the clipboard refused, and when the fetch failed", async () => {
    serve(200, "  \n");
    expect(await copyPaneHistory("s", "agent")).toBe(false);
    expect(toast).toHaveBeenLastCalledWith("No history to copy", { icon: "st-idle" });
    expect(copyText).not.toHaveBeenCalled();

    serve(200, "x");
    copyText.mockResolvedValue(false);
    expect(await copyPaneHistory("s", "agent")).toBe(false);
    expect(toast).toHaveBeenLastCalledWith("Copy failed");

    serve(500, "boom");
    expect(await copyPaneHistory("s", "agent")).toBe(false);
    expect(String(toast.mock.lastCall?.[0])).toMatch(/^History copy failed: /);
  });

  it("uses history already in hand instead of fetching it again", async () => {
    const fetch = serve(200, "fresh");
    copyText.mockResolvedValue(true);
    await copyPaneHistory("s", "agent", "loaded");
    expect(fetch).not.toHaveBeenCalled();
    expect(copyText).toHaveBeenCalledWith("loaded");
    expect(await fetchPaneHistory("s", "agent")).toBe("fresh");
  });
});
