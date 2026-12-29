/** Recently closed's "Often used" row (components/dialogs/OftenUsed.tsx,
 * lib/oftenUsed.ts, GET /api/often-used).
 *
 * Pinned: nothing new for a person with one project or none; at most five,
 * hidden ones out, names told apart; "2 open" counts this computer's live
 * sessions in the folder and goes to the newest; a click closes the window
 * and opens New on the folder (the store's form prefill); the filter keeps
 * only that project's closed rows and says so when there are none; ✕ hides
 * it, remembered, and the toast's Undo brings it back; the keyboard moves
 * along the row and down into the list; every button has a screen reader
 * name and the icon-only ones a tooltip; the window's search matches a
 * project by name or folder; the route failing or missing shows no row. The
 * vitest environment is node: the row renders through react-dom/server, the
 * buttons' work is driven through rowActions. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";

const api = vi.fn();
vi.mock("../api/client", async (orig) => ({
  ...((await orig()) as object),
  api: (...a: unknown[]) => api(...a),
}));

const store = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (store.has(k) ? store.get(k)! : null),
  setItem: (k: string, v: string) => void store.set(k, String(v)),
  removeItem: (k: string) => void store.delete(k),
  clear: () => store.clear(),
});

const lib = await import("../lib/oftenUsed");
const { OftenUsedRow, rowActions, arrowStep, hiddenText } = await import("../components/dialogs/OftenUsed");
const { emptyInProject } = await import("../components/dialogs/RecentDialog");
const { findUnlabelledIconOnly } = await import("../icons");
const { useUi } = await import("../state/store");
import RECENT_SRC from "../components/dialogs/RecentDialog.tsx?raw";
import ROW_CSS from "../components/dialogs/OftenUsed.css?raw";

const P = (path: string, short = path.replace("/home/me", "~")): import("../lib/oftenUsed").OftenProject => ({
  path,
  name: path.split("/").pop() || path,
  short,
});
const FIVE = ["acme-api", "site", "rig-tools", "notes", "infra", "docs", "extra"].map((n) => P("/home/me/code/" + n));

function inst(over: Partial<Instance>): Instance {
  return { title: "t", path: "", status: "running", ...over } as Instance;
}

function render(props: Partial<Parameters<typeof OftenUsedRow>[0]> = {}) {
  return renderToStaticMarkup(
    createElement(OftenUsedRow, {
      projects: [],
      instances: [],
      filter: null,
      onOpen: () => {},
      onGoTo: () => {},
      onFilter: () => {},
      onHide: () => {},
      ...props,
    })
  );
}

beforeEach(() => {
  store.clear();
  api.mockReset();
});

describe("which projects show", () => {
  it("nothing for one project or none", () => {
    expect(lib.shownProjects([], [])).toEqual([]);
    expect(lib.shownProjects(null, [])).toEqual([]);
    expect(lib.shownProjects([FIVE[0]], [])).toEqual([]);
    expect(render({ projects: lib.shownProjects([FIVE[0]], []) })).toBe("");
    // Two, of which one is hidden, is one: nothing.
    expect(lib.shownProjects(FIVE.slice(0, 2), [FIVE[1].path])).toEqual([]);
  });

  it("at most five, best first, the hidden ones out and the next one in", () => {
    expect(lib.shownProjects(FIVE, []).map((p) => p.name)).toEqual(["acme-api", "site", "rig-tools", "notes", "infra"]);
    expect(lib.shownProjects(FIVE, [FIVE[1].path + "/"]).map((p) => p.name)).toEqual([
      "acme-api",
      "rig-tools",
      "notes",
      "infra",
      "docs",
    ]);
  });

  it("two projects with one name are told apart by the folder above", () => {
    const got = lib.shownProjects([P("/home/me/code/acme/api"), P("/home/me/rig/api"), P("/srv/web")], []);
    expect(got.map((p) => p.name)).toEqual(["acme/api", "rig/api", "web"]);
  });

  it("the route failing, or an older server without it, is no row", async () => {
    api.mockRejectedValueOnce(new Error("404"));
    expect(await lib.fetchOftenUsed()).toEqual([]);
    api.mockResolvedValueOnce({ projects: FIVE.slice(0, 3) });
    expect((await lib.fetchOftenUsed()).length).toBe(3);
    expect(api).toHaveBeenLastCalledWith("/api/often-used");
  });
});

describe("the row", () => {
  const three = lib.shownProjects(FIVE.slice(0, 3), []);

  it("name first, then the folder in grey; one button opens New there", () => {
    const html = render({ projects: three });
    expect(html).toContain('aria-label="Often used projects"');
    expect(html.indexOf(">acme-api<")).toBeLessThan(html.indexOf(">~/code/acme-api<"));
    expect(html).toContain('class="often-path"');
    expect(html).toContain('aria-label="New session in acme-api, ~/code/acme-api"');
    expect(html).toContain('title="New session in /home/me/code/acme-api"');
  });

  it("every button has a screen reader name, the icon-only ones a tooltip too", () => {
    const html = render({ projects: three, filter: three[0] });
    expect(findUnlabelledIconOnly(html)).toEqual([]);
    expect(html).toContain('aria-label="Don&#x27;t show site"');
    expect(html).toContain('title="Don&#x27;t show"');
    expect(html).toContain('aria-label="Show only acme-api&#x27;s closed sessions"');
    // The filter that is on says so (and how to take it off).
    expect(html).toMatch(/aria-pressed="true"[^>]*title="Show every closed session"|title="Show every closed session"[^>]*aria-pressed="true"/);
    expect((html.match(/aria-pressed="true"/g) || []).length).toBe(1);
  });

  it('"2 open" counts this computer\'s live sessions in the folder', () => {
    const live = [
      inst({ title: "a1", path: "/home/me/code/acme-api" }),
      inst({ title: "a2", path: "/home/me/code/acme-api/" }),
      inst({ title: "laptop::a3", path: "/home/me/code/acme-api", device: "laptop" }),
      inst({ title: "s1", path: "/home/me/code/site" }),
      inst({ title: "x", path: "/home/me/code/acme-api-2" }),
    ];
    expect(lib.openIn(three[0], live).map((i) => i.title)).toEqual(["a1", "a2"]);
    const html = render({ projects: three, instances: live });
    expect(html).toContain(">2 open<");
    expect(html).toContain(">1 open<");
    expect(html).toContain('aria-label="Go to the 2 open in acme-api"');
    expect(html).toContain('aria-label="New session in acme-api, ~/code/acme-api, 2 open"');
    expect((html.match(/often-live/g) || []).length).toBe(2);
  });

  it("uses the design tokens and the mono font, no raw colours", () => {
    expect(ROW_CSS).not.toMatch(/#[0-9a-f]{3,8}\b|rgba?\(/i);
    expect(ROW_CSS).not.toMatch(/font-size:\s*\d+px/);
    expect(ROW_CSS).toMatch(/\.often-path\s*{[^}]*var\(--mono\)/);
  });
});

describe("what the buttons do", () => {
  const three = lib.shownProjects(FIVE.slice(0, 3), []);
  const deps = () => ({
    onLeave: vi.fn(),
    onFilter: vi.fn(),
    setHidden: vi.fn(),
    openNew: vi.fn(),
    select: vi.fn(),
    say: vi.fn(),
  });

  it("a click closes the window and opens New on the folder; nothing starts", () => {
    const d = deps();
    rowActions(d).onOpen(three[1]);
    expect(d.onLeave).toHaveBeenCalledOnce();
    expect(d.openNew).toHaveBeenCalledWith(three[1]);
    expect(api).not.toHaveBeenCalled();
  });

  it("New opens Home's field with New session, every card on the folder", async () => {
    const { takeHomeNew } = await import("../components/home/homeOpen");
    lib.openNewIn(three[0]);
    expect(takeHomeNew()).toEqual({ repo: "/home/me/code/acme-api" });
    // Nothing starts by itself, and New's dialog stays closed.
    expect(useUi.getState().openDialog).not.toBe("new-session");
  });

  it('"2 open" goes to the newest of them', () => {
    const d = deps();
    rowActions(d).onGoTo(three[0], [inst({ title: "a1" }), inst({ title: "a2" })]);
    expect(d.select).toHaveBeenCalledWith("a1");
    expect(d.onLeave).toHaveBeenCalledOnce();
  });

  it("the filter keeps only that project's closed rows, and says so when none", () => {
    const d = deps();
    rowActions(d).onFilter(three[0]);
    expect(d.onFilter).toHaveBeenCalledWith(three[0]);
    const api = lib.projectPaths(three[0]);
    expect(lib.rowInProject({ path: "/home/me/.mindflock/worktrees/x", repo: "/home/me/code/acme-api" }, api)).toBe(true);
    expect(lib.rowInProject({ path: "/home/me/code/acme-api" }, api)).toBe(true);
    expect(lib.rowInProject({ path: "/home/me/code/site", repo: "" }, api)).toBe(false);
    // A row whose folder is another spelling the server counted for it (a
    // worktree of it, the folder through a link) is in it too.
    const linked = { ...three[0], also: ["/var/h/code/acme-api", "/home/me/wt/acme-fix"] };
    expect(lib.rowInProject({ path: "/x", repo: "/var/h/code/acme-api" }, lib.projectPaths(linked))).toBe(true);
    expect(lib.rowInProject({ path: "/home/me/wt/acme-fix" }, lib.projectPaths(linked))).toBe(true);
    expect(lib.openIn(linked, [inst({ title: "w", path: "/home/me/wt/acme-fix" })]).length).toBe(1);
    expect(emptyInProject("acme-api")).toBe("Nothing closed in acme-api.");
    expect(emptyInProject("acme-api", "fix")).toBe("Nothing in acme-api matches “fix”.");
    // The window filters its list by it and counts "N of M" while it is on.
    expect(RECENT_SRC).toMatch(/!project \|\| rowInProject\(e, projectPaths\(project\)\)/);
    expect(RECENT_SRC).toMatch(/const filtering = !!query\.trim\(\) \|\| !!project/);
  });

  it("✕ hides it, remembered, and Undo in the toast brings it back", () => {
    const d = deps();
    const acts = rowActions(d);
    acts.onHide(three[1]);
    expect(lib.loadHidden()).toEqual(["/home/me/code/site"]);
    expect(d.setHidden).toHaveBeenLastCalledWith(["/home/me/code/site"]);
    const [msg, opts] = d.say.mock.calls[0];
    expect(msg).toBe(hiddenText(three[1]));
    expect(msg).toBe("Hidden site from Often used");
    expect(opts.action.label).toBe("Undo");
    expect(opts.action.ariaLabel).toBe("Show site in Often used again");
    // Remembered: a fresh look at the list leaves it out.
    expect(lib.shownProjects(FIVE.slice(0, 3), lib.loadHidden()).map((p) => p.name)).toEqual(["acme-api", "rig-tools"]);
    opts.action.onClick();
    expect(lib.loadHidden()).toEqual([]);
    expect(d.setHidden).toHaveBeenLastCalledWith([]);
    // Hiding twice keeps one entry; a broken store reads as nothing hidden.
    expect(lib.hide(lib.hide([], "/a"), "/a/")).toEqual(["/a"]);
    store.set(lib.HIDDEN_KEY, "{not json");
    expect(lib.loadHidden()).toEqual([]);
  });
});

describe("keyboard and search", () => {
  it("Left/Right move along the row (wrapping), Home/End, Down into the list", () => {
    expect(arrowStep("ArrowRight", 0, 4)).toBe(1);
    expect(arrowStep("ArrowRight", 3, 4)).toBe(0);
    expect(arrowStep("ArrowLeft", 0, 4)).toBe(3);
    expect(arrowStep("Home", 2, 4)).toBe(0);
    expect(arrowStep("End", 0, 4)).toBe(3);
    expect(arrowStep("ArrowDown", 1, 4)).toBe("down");
    expect(arrowStep("Enter", 1, 4)).toBeNull();
    expect(arrowStep("ArrowRight", 0, 0)).toBeNull();
    // Every control is a real button: Tab reaches each one.
    const html = render({ projects: lib.shownProjects(FIVE.slice(0, 2), []) });
    expect(html).not.toMatch(/tabindex="-1"/);
    expect((html.match(/<button type="button"/g) || []).length).toBe(6);
  });

  it("the window's search matches a project by its name or its folder", () => {
    const p = P("/home/me/code/acme-api");
    expect(lib.projectMatches(p, "acme")).toBe(true);
    expect(lib.projectMatches(p, "code/acme")).toBe(true);
    expect(lib.projectMatches(p, "site")).toBe(false);
    expect(RECENT_SRC).toMatch(/<OftenUsed query=\{query\}/);
  });
});
