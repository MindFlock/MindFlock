/** One way to end a session, and shortcuts that cannot fire by accident.
 *
 *  - the Ctrl+W / Delete guard: any dialog or overlay (store slot OR a visible
 *    [role=dialog] / .modal / .dialog / .palette / [data-modal] in the DOM),
 *    and any typing target (inputs, contenteditable, a terminal) stands it down
 *  - the row menu's two end verbs: Close (moves it to Recently closed) and
 *    Delete… (an inline confirm strip), Pause saying it stays in the sidebar,
 *    and no "End" / "Delete + wipe" wording anywhere
 *  - the 409 "folder in use" card, and the "N worker sessions kept running" note
 *  - no native confirm() / prompt() / alert() anywhere under src/ — the desktop
 *    app implements none of them, so each one is a button that silently does
 *    nothing there
 *
 * The DOM in these tests is a hand-rolled stand-in (the suite runs under the
 * node environment; jsdom is not a dependency of this frontend). The guard
 * reads only `querySelectorAll`, `getElementById`, `activeElement`, `closest`,
 * `classList` and `hidden`, which the stand-in provides. */

/// <reference types="vite/client" />
import { describe, it, expect, afterEach, vi } from "vitest";
import { ApiError } from "../api/client";
import { KEYMAP, OVERLAY_SELECTOR, endShortcutAllowed, modalOpen, overlayOpen, typingTarget } from "../lib/keymap";
import { useUi, type DialogName } from "../state/store";
import { folderInUse, folderInUseText, keptRunningText } from "../lib/sessionActions";
import { SESSION_ACTIONS, actionCtx, actionNote } from "../lib/sessionActionTable";
import { sessionMenu } from "../lib/sessionMenu";
import type { Instance } from "../api/types";

/** Every module the app ships (never the tests), source keyed by its path
 * under src/. Vite's glob rather than a directory walk: this project installs
 * no node types. */
const SOURCES: Record<string, string> = Object.fromEntries(
  Object.entries(
    import.meta.glob<string>(["../**/*.{ts,tsx}", "!../__tests__/**"], {
      query: "?raw",
      import: "default",
      eager: true,
    })
  ).map(([path, text]) => [path.replace(/^\.\.\//, ""), text])
);
const read = (rel: string): string => {
  const text = SOURCES[rel];
  if (text === undefined) throw new Error("no such source: " + rel);
  return text;
};
const codeFiles = () => Object.keys(SOURCES).filter((p) => /\.tsx?$/.test(p));

/** Source minus comments and string literals: the app explains at length WHY
 * there is no confirm(), and that explanation is not a call. */
const strip = (s: string) =>
  s
    .replace(/\/\*[\s\S]*?\*\//g, "")
    .replace(/(^|[^:\\"'`])\/\/[^\n]*/g, "$1")
    .replace(/`(?:[^`\\]|\\.)*`/g, "``")
    .replace(/"(?:[^"\\\n]|\\.)*"/g, '""')
    .replace(/'(?:[^'\\\n]|\\.)*'/g, "''");

// --- a tiny DOM stand-in -----------------------------------------------------

interface FakeEl {
  tagName: string;
  className?: string;
  hidden?: boolean;
  isContentEditable?: boolean;
  parent?: FakeEl | null;
  classList: { contains(c: string): boolean };
  hasAttribute(name: string): boolean;
  closest(sel: string): FakeEl | null;
}

/** `sel` is matched the simple way: ".cls" against the class list, "[hidden]"
 * against the hidden flag, "tag" against the tag name — enough for the few
 * selectors the guard uses (".hidden, [hidden]", ".xterm, …", ".cm-root"). */
function el(tagName: string, opts: Partial<FakeEl> = {}): FakeEl {
  const classes = String(opts.className || "").split(/\s+/).filter(Boolean);
  const node: FakeEl = {
    tagName,
    className: opts.className,
    hidden: !!opts.hidden,
    isContentEditable: !!opts.isContentEditable,
    parent: opts.parent ?? null,
    classList: { contains: (c) => classes.includes(c) },
    hasAttribute: (name) => name === "hidden" && !!opts.hidden,
    closest(sel) {
      const alts = sel.split(",").map((s) => s.trim());
      // eslint-disable-next-line @typescript-eslint/no-this-alias
      let cur: FakeEl | null = this;
      while (cur) {
        const c = cur;
        if (
          alts.some((a) =>
            a.startsWith(".")
              ? c.classList.contains(a.slice(1))
              : a === "[hidden]"
                ? !!c.hidden
                : c.tagName.toLowerCase() === a.toLowerCase()
          )
        )
          return cur;
        cur = cur.parent ?? null;
      }
      return null;
    },
  };
  return node;
}

const g = globalThis as Record<string, unknown>;
const hadDoc = "document" in g;
const prevDoc = g.document;
const hadWin = "window" in g;
const prevWin = g.window;

function withDom(opts: { overlays?: FakeEl[]; active?: FakeEl | null; byId?: Record<string, FakeEl> } = {}) {
  const overlays = opts.overlays || [];
  g.document = {
    activeElement: opts.active ?? el("BODY"),
    querySelectorAll: (sel: string) => {
      expect(sel).toBe(OVERLAY_SELECTOR);
      return overlays;
    },
    getElementById: (id: string) => opts.byId?.[id] ?? null,
  };
  // No getComputedStyle: the stand-in has no layout, so the guard must decide
  // on the class/attribute signals alone.
  g.window = {};
}

afterEach(() => {
  useUi.getState().closeDialog();
  useUi.setState({ focused: null } as never);
  if (hadDoc) g.document = prevDoc;
  else delete g.document;
  if (hadWin) g.window = prevWin;
  else delete g.window;
});

// --- the guard -----------------------------------------------------------------

describe("Ctrl+W / Delete guard: dialogs and overlays", () => {
  const closeBinding = () => KEYMAP.find((e) => e.id === "close")!;
  const deleteBinding = () => KEYMAP.find((e) => e.aliasOf === "close")!;

  it("fires only with a focused session, nothing open and nothing focused for typing", () => {
    withDom();
    expect(endShortcutAllowed()).toBe(false); // no focused session
    useUi.setState({ focused: "sess-A" } as never);
    expect(endShortcutAllowed()).toBe(true);
    expect(closeBinding().when!()).toBe(true);
    expect(deleteBinding().when!()).toBe(true);
  });

  it("stands down for EVERY dialog in the store slot — including the ones the old allow-list missed", () => {
    useUi.setState({ focused: "sess-A" } as never);
    withDom();
    const names: DialogName[] = [
      "palette",
      "settings",
      "make-pr",
      "setup",
      "shortcuts",
      "assistant-agent",
      "new-session",
      "recent",
      "commit",
      "rename",
      "intake",
      "customize",
      "prompts",
      "verify",
      "extension",
      "red-zones",
    ];
    for (const name of names) {
      useUi.getState().openDialogFor(name);
      expect(overlayOpen(), name).toBe(true);
      expect(modalOpen(), name).toBe(true);
      expect(closeBinding().when!(), name).toBe(false);
      expect(deleteBinding().when!(), name).toBe(false);
      useUi.getState().closeDialog();
    }
    expect(endShortcutAllowed()).toBe(true);
  });

  it("stands down for any VISIBLE dialog-shaped element the store never heard of", () => {
    useUi.setState({ focused: "sess-A" } as never);
    for (const cls of ["modal", "dialog", "palette", "templates-modal"]) {
      withDom({ overlays: [el("DIV", { className: cls })] });
      expect(endShortcutAllowed(), cls).toBe(false);
    }
    // A [role=dialog] or [data-modal] node reaches the guard through the same
    // selector: whatever querySelectorAll hands back counts when visible.
    withDom({ overlays: [el("SECTION")] });
    expect(endShortcutAllowed()).toBe(false);
  });

  it("ignores a dialog-shaped element that is hidden (class, attribute, or a hidden ancestor)", () => {
    useUi.setState({ focused: "sess-A" } as never);
    withDom({ overlays: [el("DIV", { className: "modal hidden" })] });
    expect(endShortcutAllowed()).toBe(true);
    withDom({ overlays: [el("DIV", { className: "modal", hidden: true })] });
    expect(endShortcutAllowed()).toBe(true);
    const wrap = el("DIV", { className: "hidden" });
    withDom({ overlays: [el("DIV", { className: "modal", parent: wrap })] });
    expect(endShortcutAllowed()).toBe(true);
  });

  it("still counts the keyboard-holding popovers that are not dialogs (bell, Prompts menu, break screen)", () => {
    useUi.setState({ focused: "sess-A" } as never);
    // (The ⏩ picker, "fast-track-menu", is gone with the ⏩ button: T-042.)
    for (const id of ["notif-pop", "prompts-menu", "break-screen"]) {
      withDom({ byId: { [id]: el("DIV") } });
      expect(endShortcutAllowed(), id).toBe(false);
      withDom({ byId: { [id]: el("DIV", { className: "hidden" }) } });
      expect(endShortcutAllowed(), id).toBe(true);
    }
  });

  it("the selector names every overlay shape the app draws", () => {
    for (const part of ['[role="dialog"]', ".modal", ".dialog", ".palette", "[data-modal]"]) {
      expect(OVERLAY_SELECTOR).toContain(part);
    }
  });
});

describe("Ctrl+W / Delete guard: typing targets", () => {
  it("names inputs, textareas, selects, contenteditable and anything inside a terminal", () => {
    expect(typingTarget(el("INPUT") as unknown as Element)).toBe(true);
    expect(typingTarget(el("TEXTAREA") as unknown as Element)).toBe(true);
    expect(typingTarget(el("SELECT") as unknown as Element)).toBe(true);
    expect(typingTarget(el("DIV", { isContentEditable: true }) as unknown as Element)).toBe(true);
    const term = el("DIV", { className: "xterm" });
    expect(typingTarget(el("TEXTAREA", { className: "xterm-helper-textarea", parent: term }) as unknown as Element)).toBe(true);
    expect(typingTarget(el("CANVAS", { parent: term }) as unknown as Element)).toBe(true);
    expect(typingTarget(el("BUTTON") as unknown as Element)).toBe(false);
    expect(typingTarget(null)).toBe(false);
  });

  it("BOTH bindings stand down while typing — Ctrl+W at a shell is delete-word, not 'end this session'", () => {
    useUi.setState({ focused: "sess-A" } as never);
    const close = KEYMAP.find((e) => e.id === "close")!;
    const del = KEYMAP.find((e) => e.aliasOf === "close")!;
    const term = el("DIV", { className: "xterm" });
    for (const active of [
      el("INPUT"),
      el("TEXTAREA"),
      el("SELECT"),
      el("DIV", { isContentEditable: true }),
      el("TEXTAREA", { className: "xterm-helper-textarea", parent: term }),
    ]) {
      withDom({ active });
      expect(close.when!(), active.tagName + "/" + active.className).toBe(false);
      expect(del.when!(), active.tagName + "/" + active.className).toBe(false);
    }
    withDom({ active: el("BUTTON", { className: "foot-link" }) });
    expect(close.when!()).toBe(true);
    expect(del.when!()).toBe(true);
  });

  it("BOTH bindings stand down inside an extension's window — Delete on a To-do row is the row's", () => {
    // 2026-12-07: Delete on a focused row of the To-do window closed the
    // session the store still called focused (the keymap listens in capture,
    // so the window never saw the key).
    useUi.setState({ focused: "sess-A" } as never);
    const close = KEYMAP.find((e) => e.id === "close")!;
    const del = KEYMAP.find((e) => e.aliasOf === "close")!;
    const surface = el("DIV", { className: "ext-surface mfx-todo mfx-todo-root" });
    const scroll = el("DIV", { className: "mfx-todo-scroll", parent: surface });
    for (const active of [surface, el("DIV", { className: "mfx-todo-row", parent: scroll }), el("BUTTON", { className: "mfx-fu-btn", parent: scroll })]) {
      withDom({ active });
      expect(close.when!(), active.className).toBe(false);
      expect(del.when!(), active.className).toBe(false);
    }
  });
});

// --- the two verbs ---------------------------------------------------------------

describe("the row menu ends a session in exactly two ways", () => {
  const row = read("components/sidebar/SidebarRow.tsx");
  // The row's ⋯ and the pane's ⋯ draw ONE model (lib/sessionMenu).
  const menuSrc = read("components/sidebar/SessionMenu.tsx");
  const caps = { git: true, tailscale: true, ticketing: true };
  const model = (o: Partial<Instance> = {}) => {
    const inst = { title: "s", status: "ready", branch: "b", ...o } as Instance;
    return sessionMenu(inst, actionCtx("s", { inst, caps }));
  };
  const danger = (o: Partial<Instance> = {}) => model(o).groups.find((g) => g.id === "danger")!.items;

  it("Close says where the session goes, under the verb", () => {
    // The words are the action table's (the palette and Ctrl+W read the same row).
    expect(SESSION_ACTIONS.close.short).toBe("Close");
    expect(SESSION_ACTIONS.close.keys).toBe("Ctrl+W");
    expect(SESSION_ACTIONS.close.note).toBe("stops the agent and moves it to Recently closed");
    const close = danger()[0];
    expect(close.key).toBe("close");
    expect(close.label).toBe("Close");
    expect(close.keys).toBe("Ctrl+W");
    expect(close.note).toBe("stops the agent and moves it to Recently closed");
    // The menu is a ui/Menu (T-024): a row has room for a short note only, as
    // its muted detail; a sentence like this one stays the palette's.
    expect(menuSrc).toContain("const note = it.note && it.note.length <= DETAIL_MAX ? it.note : undefined;");
  });

  it("Pause, Sleep, Close and Delete each say under them how they differ (newcomer judge 5, finding 5)", async () => {
    const { STOP_LINES } = await import("../lib/sessionMenu");
    const { sessionMenuEntries } = await import("../components/sidebar/SessionMenu");
    const inst = { title: "s", status: "ready", branch: "b", started: true } as Instance;
    const m = model({ started: true });
    const all = [...m.groups.flatMap((g) => g.items), ...m.more];
    const sub = (key: string) => all.find((i) => i.key === key)?.sub;
    expect(sub("pause")).toBe(STOP_LINES.pause);
    expect(sub("close")).toBe(STOP_LINES.close);
    expect(sub("delete")).toBe(STOP_LINES.delete);
    expect(sub("couldntDo")).toBe(STOP_LINES.couldntDo);
    // What stops, what stays, how to get it back.
    expect(STOP_LINES.pause).toMatch(/Stops the agent.*Resume/);
    // Sleep tells one story (whole-day judge, fault 14): the pane's words.
    expect(STOP_LINES.sleep).toMatch(/free memory\. Wakes on your next message$/);
    expect(STOP_LINES.close).toMatch(/Recently closed/);
    // Delete keeps a branch whose commits are nowhere else (judge 10 daily 5).
    // Its folder moves whole to Left over, and Reopen brings it all back
    // (the cleanup story: never "for good").
    expect(STOP_LINES.delete).toBe("Ends it and puts its folder away; Reopen brings it all back");
    // A session working in place keeps its folder: Delete never says otherwise.
    expect(danger({ in_place: true })[1].sub).toBe(STOP_LINES.deleteInPlace);
    // Short enough for the menu's width; drawn as the row's second line.
    for (const line of Object.values(STOP_LINES)) expect(line.length).toBeLessThanOrEqual(64);
    const entries = sessionMenuEntries({ model: sessionMenu(inst, actionCtx("s", { inst, caps })), name: "s" } as never);
    const close = entries.find((e) => "id" in e && e.id === "close") as { sub?: string };
    expect(close.sub).toBe(STOP_LINES.close);
    for (const key of ["sleep", "workers"]) expect(read("lib/sessionMenu.ts")).toContain("sub: STOP_LINES." + key);
    // The pane's ⋯ draws the same lines (seen missing in the scratch app).
    const { tileMenuEntries } = await import("../lib/paneHeader");
    const tile = tileMenuEntries(sessionMenu(inst, actionCtx("s", { inst, caps })), { onConfirm: () => {} } as never);
    const tileClose = tile.find((e) => "id" in e && e.id === "close") as { sub?: string };
    expect(tileClose.sub).toBe(STOP_LINES.close);
    // A disabled row (Sleep while on screen) keeps only its reason: the line
    // beside a long reason wrapped a word per line in the scratch app.
    expect(read("lib/paneHeader.ts")).toMatch(/out\.detail = undefined;\s*\/\/[^\n]*\n\s*out\.sub = undefined;/);
    expect(read("components/sidebar/SessionMenu.tsx")).toContain("sub: it.disabled ? undefined : it.sub,");
  });

  it("Delete… asks in a ui/Confirm with Keep it / Delete session — no confirm()", () => {
    expect(SESSION_ACTIONS.delete.short).toBe("Delete…");
    const del = danger()[1];
    expect(del.label).toBe("Delete…");
    expect(del.danger).toBe(true);
    // The cleanup story: the folder moves whole to Left over with its
    // uncommitted work, the branch goes, and Reopen brings it all back.
    expect(del.confirm).toContain("Ends the session and puts its folder in Left over, uncommitted changes and all; Reopen brings it all back.");
    expect(del.confirm).toContain("goes too; its commits stay in the repository, and Reopen brings the branch back.");
    expect(del.confirm).not.toContain("for good");
    expect(del.confirm).not.toContain("can't be brought back");
    expect(del.confirm).not.toContain("can't be undone");
    // Already asked (the strip): it deletes for real.
    expect(read("lib/sessionMenu.ts")).toContain("run: (how?: DeleteHow) => deleteSession(title, true, how)");
    // It asks in a ui/Confirm (T-024): the question names the session, the
    // body is the line above, the verb is red, and focus lands on "Keep it":
    // a second Enter after the menu's never deletes.
    const ask = menuSrc.slice(menuSrc.indexOf("export function confirmDelete("), menuSrc.indexOf("/** Runs an item:"));
    expect(ask).toContain("<Confirm");
    expect(ask).toContain("body={item.confirm}");
    expect(ask).toContain('verb={verb === "Delete" ? "Delete session" : verb}');
    expect(ask).toContain("destructive");
    expect(ask).toContain("initialFocus={keep}");
    expect(ask).toContain('".ui-confirm .ui-dlg-cancel"');
    expect(menuSrc).toContain("if (it.confirm) confirmDelete(it, name, (how) => go(it, how), it.row);");
    // A session's Delete asks the one Delete question (./DeleteConfirm): the
    // branch's unmerged commits and the box; the same focus on "Keep it".
    expect(ask).toContain('if (item.key === "delete" && row) {');
    expect(ask).toContain("askDelete([row.title], [row],");
    expect(read("components/sidebar/DeleteConfirm.tsx")).toContain("initialFocus={KEEP_FOCUS}");
    expect(strip(menuSrc)).not.toMatch(/\bconfirm\(/);
  });

  it("Pause (palette) and Close both stop the agent, and each says where the session goes", () => {
    expect(SESSION_ACTIONS.pause.note).toBe("stops the agent; keeps it in the sidebar to resume");
    expect(SESSION_ACTIONS.pause.note).not.toBe(SESSION_ACTIONS.close.note);
    // The menus offer Pause on a session that runs and Resume on a paused
    // one, each with its note under the verb.
    const session = (o = {}) => model(o).groups.find((g) => g.id === "session")!.items.map((i) => i.key);
    expect(session()).toContain("pause");
    expect(session()).not.toContain("resume");
    expect(session({ status: "paused" })).not.toContain("pause");
    const resume = model({ status: "paused" }).groups.find((g) => g.id === "session")!.items.find((i) => i.key === "resume")!;
    expect(resume.label).toBe("Resume session");
    expect(resume.note).toBe("starts the agent again in the same worktree");
    // Pause and Resume never both apply; a shared folder can't pause.
    const at = (o: Partial<Instance>) =>
      actionCtx("s", { inst: { title: "s", ...o } as Instance, caps: { git: true, tailscale: true, ticketing: true } });
    expect(SESSION_ACTIONS.pause.enabled(at({ status: "ready" }))).toBe(true);
    expect(SESSION_ACTIONS.resume.enabled(at({ status: "ready" }))).toBe(false);
    expect(SESSION_ACTIONS.pause.enabled(at({ status: "paused" }))).toBe(false);
    expect(SESSION_ACTIONS.resume.enabled(at({ status: "paused" }))).toBe(true);
    expect(SESSION_ACTIONS.pause.enabled(at({ status: "ready", peer_share: true }))).toBe(false);
    expect(actionNote("resume", at({ status: "paused" }))).toBe("starts the agent again in the same worktree");
  });

  it("the ✕ button is Close, and no 'End' / 'Delete + wipe' wording survives anywhere in the frontend", () => {
    // The ✕'s words ride in its Tooltip (1.0 row: ui/Tooltip, not a title).
    expect(row).toMatch(/label=\{[\s\S]{0,200}"Close session — stops the agent and moves it to Recently closed/);
    const offenders: string[] = [];
    for (const rel of codeFiles()) {
      const s = read(rel);
      if (/Delete \+ wipe/.test(s) || /\bEnd session\b/.test(s) || /\bEnd selected\b/.test(s) || /"Session ended/.test(s))
        offenders.push(rel);
    }
    expect(offenders).toEqual([]);
  });

  it("the palette offers Close, Delete…, and Pause or Resume", () => {
    const pal = read("components/palette/CommandPalette.tsx");
    const list = pal.slice(pal.indexOf("const PALETTE_ACTIONS"), pal.indexOf("];", pal.indexOf("const PALETTE_ACTIONS")));
    for (const id of ['"close"', '"delete"', '"pause"', '"resume"']) expect(list).toContain(id);
    expect(pal).toContain("label: `${actionLabel(id, c)} — ${name}`");
    expect(pal).toContain("if (!sessionAction(id).enabled(c)) continue;");
    expect(SESSION_ACTIONS.close.label).toBe("Close session");
    expect(SESSION_ACTIONS.delete.label).toBe("Delete session…");
    expect(SESSION_ACTIONS.pause.label).toBe("Pause session");
    expect(SESSION_ACTIONS.resume.label).toBe("Resume session");
  });

  it("the selection bar is reachable from the rail rows and asks before a Close that loses something", () => {
    // Picked in place — Ctrl/⌘/Shift-click or the row menu's Select — never a
    // footer button (it read as an afterthought down there).
    const side = read("components/sidebar/Sidebar.tsx");
    expect(side).not.toContain('id="bulk-btn"');
    const row = read("components/sidebar/SidebarRow.tsx");
    expect(row).toContain("e.ctrlKey || e.metaKey || e.shiftKey || picking");
    expect(row).toContain("useUi.getState().pickRow(title, e.shiftKey)");
    expect(read("lib/sessionMenu.ts")).toContain('label: opts.picked ? "Unselect" : "Select"');
    expect(row).toContain("useUi.getState().pickRow(title, false);");
    const bar = read("components/sidebar/SelectionBar.tsx");
    // Drawn only while something is selected (SPEC §5.2.1).
    expect(bar).toContain("if (!n || rail) return null;");
    expect(bar).toContain('<BarVerb id="selbar-close" label="Close"');
    expect(bar).toContain('id="rail-sel-close"');
    // It asks (a ui/Confirm, never a native confirm) when closing loses something.
    expect(bar).toContain("<Confirm");
    expect(bar).toContain('" on disk. One Undo brings "');
    expect(strip(bar)).not.toMatch(/\bconfirm\(/);
    // The rail's rows are picked by the row itself (./Selection), not 0.24's
    // bulk-cb nor 1.0's tick boxes.
    expect(bar).not.toContain('className="bulk-cb"');
    expect(bar).not.toContain("row-pick");
  });

  it("the bell says closed for a close and deleted only for a delete", () => {
    const bell = read("components/NotificationsBell.tsx");
    expect(bell).toContain('d.closed && !d.wiped ? "closed" : "deleted"');
  });
});

// --- 409 folder in use, children kept running ------------------------------------

describe("Delete that 409s: folder in use", () => {
  it("folderInUse reads the sessions off the 409 body and nothing else", () => {
    const held = new ApiError(409, "folder in use", { error: "folder in use", sessions: ["foo", "foo-copy"] });
    expect(folderInUse(held)).toEqual(["foo", "foo-copy"]);
    expect(folderInUse(new ApiError(409, "folder in use", { error: "folder in use" }))).toEqual([]);
    expect(folderInUse(new ApiError(409, "other", { error: "red zone", sessions: ["x"] }))).toBeNull();
    expect(folderInUse(new ApiError(500, "boom", { error: "folder in use", sessions: ["x"] }))).toBeNull();
    expect(folderInUse(new Error("folder in use"))).toBeNull();
  });

  it("the sentence names the holders and what to do", () => {
    expect(folderInUseText(["foo", "foo-copy"])).toBe("Folder in use by foo, foo-copy. Close those first.");
    expect(folderInUseText([])).toBe("Folder in use by another session. Close those first.");
  });

  it("deleteSession resolves to the holders instead of raising an error card", async () => {
    vi.resetModules();
    vi.doMock("../api/client", async () => {
      const real = await vi.importActual<typeof import("../api/client")>("../api/client");
      // Thrown as the re-imported module's own ApiError: folderInUse checks
      // `instanceof`, and resetModules gave this registry a fresh class.
      const instApi = vi.fn(async () => {
        throw new real.ApiError(409, "folder in use", { error: "folder in use", sessions: ["foo-copy"] });
      });
      return { ...real, instApi };
    });
    const popped: string[] = [];
    vi.doMock("../lib/errorPop", () => ({
      errorPop: (t: string) => popped.push(t),
      confirmPop: (t: string) => popped.push(t),
    }));
    // "Deleted …" waits for the server to take the Delete: a 409 never
    // had one to take back.
    const retracted: string[] = [];
    const said: string[] = [];
    vi.doMock("../lib/toast", () => ({ toast: (m: string) => said.push(m), retractToast: (m: string) => retracted.push(m) }));
    const { deleteSession } = await import("../lib/sessionActions");
    const client = await import("../api/client");
    await expect(deleteSession("foo", true)).resolves.toEqual({ inUse: ["foo-copy"] });
    expect(client.instApi).toHaveBeenCalledWith("foo", "/cleanup", { method: "POST" });
    expect(popped).toEqual([]);
    expect(said).toEqual([]);
    expect(retracted).toEqual([]);
    vi.doUnmock("../api/client");
    vi.doUnmock("../lib/errorPop");
    vi.doUnmock("../lib/toast");
    vi.resetModules();
  });

  it("the row draws the holders on an inline card under the row, outside the menu", () => {
    const row = read("components/sidebar/SidebarRow.tsx");
    // The menu hands a refused Delete's holders back to the row.
    expect(row).toContain("onInUse={setInUse}");
    expect(read("components/sidebar/SessionMenu.tsx")).toContain("if (inUse) onInUse?.(inUse);");
    expect(row).toMatch(/<div className="folder-in-use" role="status">\s*<span className="fiu-text">\{folderInUseText\(inUse\)\}<\/span>/);
    // In the row's tail — not inside the menu, which is a popover that
    // closes (rendered after the row, outside it).
    expect(row.indexOf('className="folder-in-use"')).toBeGreaterThan(row.indexOf('className="inst-tail"'));
    expect(row.indexOf('className="folder-in-use"')).toBeLessThan(row.indexOf("<RowMenu\n"));
  });

  it("'N worker sessions kept running' comes from the response's children", () => {
    expect(keptRunningText({ children: [] })).toBeNull();
    expect(keptRunningText(null)).toBeNull();
    expect(keptRunningText({ children: ["w1"] })).toBe("1 worker session kept running");
    expect(keptRunningText({ children: ["w1", "w2", "w3"] })).toBe("3 worker sessions kept running");
  });
});

// --- confirmations are not errors; no native dialogs --------------------------------

describe("confirmations and failures", () => {
  const acts = read("lib/sessionActions.ts");

  it("questions go on the neutral confirm card, failures on the error card, successes on a toast", () => {
    expect(acts).toMatch(/confirmPop\(\s*"Merge this PR\?"/);
    expect(acts).toMatch(/confirmPop\(\s*"Delete “"/);
    // A session's Delete asks the one Delete question (sidebar/DeleteConfirm:
    // the branch's unmerged commits and its box), never an error card.
    expect(acts).toMatch(/askDeleteNow\(\[title\], \[row \|\| \{ title \}\], "Delete " \+ displayName\(title\) \+ "\?"/);
    // Registered by the component, never imported by the lib (lazyChunk).
    expect(read("components/sidebar/DeleteConfirm.tsx")).toContain("setAskDelete(askDelete);");
    for (const title of ["Push failed", "Open PR failed", "Merge failed", "Pause failed", "Resume failed", "Delete failed", "Reopen failed", "Close failed"]) {
      expect(acts, title).toContain(`errorPop("${title}"`);
      expect(acts, title).not.toContain(`toast("${title}`);
    }
    // Delete and the missing-workspace Delete (was "Clean up") both report as "Delete failed".
    expect(acts.split('errorPop("Delete failed"').length - 1).toBeGreaterThanOrEqual(2);
    expect(acts).not.toMatch(/errorPop\(\s*"Merge this PR\?"/);
    expect(acts).not.toMatch(/errorPop\(\s*"Delete “"/);
  });

  it("the confirm card is the error card without the alarm", () => {
    const pop = read("lib/errorPop.ts");
    expect(pop).toContain('card.className = kind === "confirm" ? "cs-error cs-confirm" : "cs-error";');
    // confirmPop always ends with the harmless answer, so Enter never destroys.
    expect(pop).toContain('cancel: string = "Cancel"');
  });

  it("no native confirm() / prompt() / alert() call remains under src/", () => {
    const call = /(?<![\w.$])(?:window\.)?(confirm|prompt|alert)\s*\(/g;
    const hits: string[] = [];
    for (const rel of codeFiles()) {
      const s = strip(read(rel));
      let m: RegExpExecArray | null;
      while ((m = call.exec(s))) hits.push(rel + ": " + s.slice(Math.max(0, m.index - 30), m.index + 20).replace(/\s+/g, " "));
    }
    expect(hits).toEqual([]);
  });
});
