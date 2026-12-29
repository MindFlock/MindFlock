/** T-083: first run, steps 2 and 3 (components/firstrun/StepProject and
 * StepTask, SPEC §10.1 rows 2, 3, 3 (cont.) and the landing).
 *
 * Step 2: the repos most recently changed first (branch · "changed 2 h
 * ago" · the path from ~), the first picked, Choose another folder… / Clone
 * from a URL… / Start an empty project (the last two lead when none is
 * found), the git-missing note, and a folder that is not a git project said
 * before Continue (wave 1.20, N5). Step 3: the work box, three safe chips,
 * the summary line with every part a button (no route named, N12), the
 * sources whose sign-ins wait in Finish setting up, the
 * git identity row only when unset, and Start's one POST /api/instances.
 *
 * The vitest environment is node: the views through react-dom/server, the
 * rest pure. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import PROJECT_SRC from "../components/firstrun/StepProject.tsx?raw";
import TASK_SRC from "../components/firstrun/StepTask.tsx?raw";
import PROJECT_CSS from "../components/firstrun/stepProject.css?raw";
import TASK_CSS from "../components/firstrun/stepTask.css?raw";
import FIRSTRUN_SRC from "../components/firstrun/FirstRun.tsx?raw";
import NEW_CSS from "../components/dialogs/NewSessionDialog.css?raw";

vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})) }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const storage = new Map<string, string>();
(globalThis as Record<string, unknown>).localStorage = {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
};

const P = await import("../components/firstrun/StepProject");
const T = await import("../components/firstrun/StepTask");
const { STEP_BODIES } = await import("../components/firstrun/FirstRun");
const { queryClient } = await import("../state/queries");
const { QueryClientProvider } = await import("@tanstack/react-query");
type RecentRepo = import("../components/firstrun/StepProject").RecentRepo;
type ProjectPick = import("../components/firstrun/StepProject").ProjectPick;

const text = (html: string) =>
  html
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/&quot;/g, '"')
    .replace(/&amp;/g, "&")
    .replace(/\s+/g, " ")
    .trim();
const noop = () => {};
const NOW = 1_800_000_000;
const HOME = "/Users/me";
const repo = (name: string, ago: number, extra: Partial<RecentRepo> = {}): RecentRepo => ({
  path: `${HOME}/code/${name}`,
  name,
  is_git: true,
  source: "recent",
  branch: "main",
  changed_at: NOW - ago,
  github: false,
  ...extra,
});

describe("the card takes both steps", () => {
  it("STEP_BODIES has a body for every step, in the main bundle (no lazy import)", () => {
    expect(STEP_BODIES[2]).toBe(P.default);
    expect(STEP_BODIES[3]).toBe(T.default);
    for (const src of [FIRSTRUN_SRC, PROJECT_SRC, TASK_SRC]) {
      expect(src).not.toMatch(/React\.lazy|\blazy\(|import\(/);
    }
  });

  it("a body can continue and go back to a step (the task box's Enter, the summary's agent and folder)", () => {
    expect(FIRSTRUN_SRC).toContain("next={() => void next()} go={goFromBody}");
    expect(TASK_SRC).toContain("onAgent={() => go?.(1)}");
    expect(TASK_SRC).toContain("onProject={() => go?.(2)}");
  });
});

describe("step 2: Which project?", () => {
  it("says when a repo changed, the way a person says it", () => {
    expect(P.changedWords(0, NOW)).toBe("");
    expect(P.changedWords(NOW - 20, NOW)).toBe("changed just now");
    expect(P.changedWords(NOW - 600, NOW)).toBe("changed 10 min ago");
    expect(P.changedWords(NOW - 7200, NOW)).toBe("changed 2 h ago");
    expect(P.changedWords(NOW - 90_000, NOW)).toBe("changed yesterday");
    expect(P.changedWords(NOW - 3 * 86400, NOW)).toBe("changed 3 days ago");
    expect(P.changedWords(NOW - 65 * 86400, NOW)).toBe("changed 2 months ago");
    expect(P.changedWords(NOW - 400 * 86400, NOW)).toBe("changed over a year ago");
  });

  it("writes paths from ~", () => {
    expect(P.tildePath("/Users/me/code/api", HOME)).toBe("~/code/api");
    expect(P.tildePath("/Users/me", HOME + "/")).toBe("~");
    expect(P.tildePath("/Users/meow/api", HOME)).toBe("/Users/meow/api");
    expect(P.tildePath("/srv/api", "")).toBe("/srv/api");
  });

  it("puts a clone or an empty project beside the latest repo, else in ~/code", () => {
    expect(P.newProjectParent([repo("api", 10)], HOME)).toBe(HOME + "/code");
    expect(P.newProjectParent([{ ...repo("api", 10), path: "/srv/work/api" }], HOME)).toBe("/srv/work");
    expect(P.newProjectParent([{ ...repo("dots", 10), path: HOME + "/dots" }], HOME)).toBe(HOME + "/code");
    expect(P.newProjectParent([], HOME)).toBe(HOME + "/code");
  });

  it("names a clone's folder the way the server does (project_pick.repo_name)", () => {
    expect(P.repoNameOf("git@github.com:acme/api.git")).toBe("api");
    expect(P.repoNameOf("https://github.com/acme/web/")).toBe("web");
    expect(P.repoNameOf("https://example.com/a/b c.git")).toBe("b-c");
    expect(P.repoNameOf("")).toBe("");
  });

  it("an empty project needs a plain name", () => {
    expect(P.nameProblem("my-project")).toBe("");
    expect(P.nameProblem("  ")).toBe("Give it a name.");
    expect(P.nameProblem("a/b")).toBe("Just a name, no slashes.");
    expect(P.nameProblem("..")).toBe("Give it a name.");
  });

  it("keeps the server's order; a folder chosen here that it doesn't list goes on top, once", () => {
    const found = [repo("api", 10), repo("web", 100)];
    expect(P.listRows(found, []).map((r) => r.name)).toEqual(["api", "web"]);
    const chosen = repo("notes", 0, { path: "/tmp/notes", is_git: false, source: "chosen" });
    expect(P.listRows(found, [chosen]).map((r) => r.name)).toEqual(["notes", "api", "web"]);
    // Already listed: it stays in its place with the server's facts.
    expect(P.listRows(found, [{ ...found[1], changed_at: 0 }])[1].changed_at).toBe(NOW - 100);
  });

  it("remembers the pick for step 3 and a reload", () => {
    const pick: ProjectPick = { kind: "repo", path: "/x/api", name: "api", branch: "main", github: true, isGit: true };
    P.firstRunProject.set(pick);
    expect(JSON.parse(storage.get("mf_first_run_project")!)).toEqual(pick);
    expect(P.firstRunProject.get()).toEqual(pick);
    P.firstRunProject.set(null);
    expect(storage.has("mf_first_run_project")).toBe(false);
    expect(P.firstRunProject.get()).toBeNull();
  });

  const view = (o: Partial<import("../components/firstrun/StepProject").StepProjectViewProps> = {}) =>
    renderToStaticMarkup(
      createElement(P.StepProjectBody, {
        loading: false,
        loadFailed: false,
        onRetry: noop,
        rows: [repo("acme-api", 7200), repo("acme-web", 90_000)],
        now: NOW,
        hidden: 0,
        onShowAll: noop,
        home: HOME,
        git: true,
        none: false,
        pick: P.pickOf(repo("acme-api", 7200)),
        onPick: noop,
        panel: "",
        onPanel: noop,
        parent: HOME + "/code",
        onAdd: noop,
        onEmpty: noop,
        ...o,
      })
    );

  it("lists each repo: name, branch · changed …, the path; the picked one checked", () => {
    const html = view();
    const t = text(html);
    expect(t).toContain("acme-api main · changed 2 h ago");
    expect(t).toContain("~/code/acme-api");
    expect(t).toContain("acme-web main · changed yesterday");
    expect(html.match(/aria-checked="true"/g)).toHaveLength(1);
    expect(html).toMatch(/aria-checked="true"[^>]*class="fr-repo is-on"/);
    expect(t).toMatch(/Choose another folder… Clone from a URL… Start an empty project$/);
  });

  it("none found: says so, and Start an empty project and Clone lead", () => {
    const html = view({ rows: [], none: true, pick: null });
    const t = text(html);
    expect(t).toContain(P.NONE_FOUND_LINE);
    expect(t).toMatch(/Start an empty project Clone from a URL… Choose another folder…$/);
    expect(html).not.toContain("fr-repo ");
  });

  it("without git: the one note (sessions still run, in the folder itself)", () => {
    expect(text(view({ git: false }))).toContain("Git isn't installed — sessions still run, but in the folder itself.");
    expect(text(view())).not.toContain("Git isn't installed");
  });

  it("the open way draws inline, in the card (the folder browser, the URL, the name)", () => {
    expect(view({ panel: "folder" })).toContain('id="repo-browser"');
    const clone = text(view({ panel: "clone" }));
    expect(clone).toContain("Into");
    expect(clone).toContain("Clone");
    expect(view({ panel: "empty" })).toContain('value="my-project"');
    expect(PROJECT_SRC).toContain('"/api/repos/clone"');
    expect(PROJECT_SRC).toContain('"/api/repos/recent"');
  });

  it("more than five repos: four, then Show all", () => {
    const t = text(view({ rows: [1, 2, 3, 4].map((i) => repo("r" + i, i)), hidden: 3 }));
    expect(t).toContain("Show all 7");
  });
});

describe("step 2: a folder that is not a git project (wave 1.20, N5)", () => {
  const plain = (path: string, extra: Partial<ProjectPick> = {}): ProjectPick =>
    ({ kind: "repo", path, name: path.split("/").pop() || path, branch: "", github: false, isGit: false, ...extra }) as ProjectPick;
  const view = (o: Partial<import("../components/firstrun/StepProject").StepProjectViewProps> = {}) =>
    renderToStaticMarkup(
      createElement(P.StepProjectBody, {
        loading: false,
        loadFailed: false,
        onRetry: noop,
        rows: [repo("acme-api", 7200)],
        now: NOW,
        hidden: 0,
        onShowAll: noop,
        home: HOME,
        git: true,
        none: false,
        pick: plain(HOME + "/notes"),
        onPick: noop,
        panel: "",
        onPanel: noop,
        parent: HOME + "/code",
        onAdd: noop,
        onEmpty: noop,
        ...o,
      })
    );

  it("is said before going on: Pick another folder, Make it a project, and quiet Go on anyway", () => {
    const html = view();
    const t = text(html);
    expect(t).toContain("This folder is not a git project. The agent would change your files directly.");
    expect(t).toMatch(/Pick another folder Make it a project Go on anyway/);
    expect(html).toMatch(/class="btn btn-ghost btn-sm[^"]*fr-nogit-anyway/);
    // A git project asks nothing.
    expect(view({ pick: P.pickOf(repo("acme-api", 7200)) })).not.toContain("fr-nogit");
  });

  it("the home folder (or one above it) is never made a project", () => {
    for (const top of [HOME, "/Users", "/"]) {
      const t = text(view({ pick: plain(top) }));
      expect(t).toContain("This is your whole home folder, and it is not a git project.");
      expect(t).not.toContain("Make it a project");
      expect(t).toContain("Go on anyway");
    }
    expect(P.homeOrAbove(HOME + "/", HOME)).toBe(true);
    expect(P.homeOrAbove(HOME + "/notes", HOME)).toBe(false);
  });

  it("answered, one quiet line says what was chosen; Continue waits for the answer", () => {
    expect(text(view({ pick: plain(HOME + "/notes", { makeRepo: true }) }))).toContain("It becomes a git project first.");
    expect(text(view({ pick: plain(HOME + "/notes", { direct: true }) }))).toContain("The agent will change the files in this folder directly.");
    expect(P.folderAsk(plain(HOME + "/notes"), true)).toBe(true);
    expect(P.folderAsk(plain(HOME + "/notes", { makeRepo: true }), true)).toBe(false);
    expect(P.folderAsk(plain(HOME + "/notes", { direct: true }), true)).toBe(false);
    expect(P.folderAsk(P.pickOf(repo("acme-api", 1)), true)).toBe(false);
    // Without git every folder is plain: it asks until gone on with.
    expect(P.folderAsk(P.pickOf(repo("acme-api", 1)), false)).toBe(true);
    expect(PROJECT_SRC).toContain("setReady(!!pick && (pick.kind !== \"empty\" || emptyOk) && !folderAsk(pick, git));");
  });

  it("'Your folder stays as it is' only while it is true", () => {
    expect(P.keepsFolder(P.pickOf(repo("acme-api", 1)), true)).toBe(true);
    expect(P.keepsFolder({ kind: "empty", path: "/x", name: "x" }, true)).toBe(true);
    expect(P.keepsFolder(plain(HOME + "/notes", { makeRepo: true }), true)).toBe(true);
    expect(P.keepsFolder(plain(HOME + "/notes"), true)).toBe(false);
    expect(P.keepsFolder(plain(HOME + "/notes", { direct: true }), true)).toBe(false);
    expect(P.keepsFolder(P.pickOf(repo("acme-api", 1)), false)).toBe(false);
    expect(PROJECT_SRC).toContain("setLead?.(keeps ? null : PLAIN_LEAD);");
    expect(FIRSTRUN_SRC).toContain("{lead ?? q.lead}");
  });

  it("Make it a project git-inits the folder at Start (its own branch); Go on anyway works in it", () => {
    const base = { task: "t", agent: "claude", git: true, plan: "", name: "", skipFlag: "" };
    const made = T.startBody({ ...base, project: plain("/x/notes", { makeRepo: true }) });
    expect(made.init_repo).toBe(true);
    expect(made).not.toHaveProperty("in_place");
    expect(made).not.toHaveProperty("create_folder");
    const direct = T.startBody({ ...base, project: plain("/x/notes", { direct: true }) });
    expect(direct.in_place).toBe(true);
    expect(direct).not.toHaveProperty("init_repo");
  });
});

describe("step 3: What should it do first?", () => {
  const pick: ProjectPick = { kind: "repo", path: HOME + "/code/acme-api", name: "acme-api", branch: "main", github: true, isGit: true };

  it("names the branch from the task (the server's rule), or the name typed", () => {
    expect(T.branchName("add a /health endpoint", "")).toBe("add-health-endpoint");
    expect(T.branchName("add a /health endpoint", "  mine ")).toBe("mine");
    expect(T.branchName("", "")).toBe("");
  });

  it("a branch of its own only in a git repo (or an empty project made one, or a folder said to become one)", () => {
    expect(T.ownBranch(pick, true)).toBe(true);
    expect(T.ownBranch({ ...pick, isGit: false }, true)).toBe(false);
    expect(T.ownBranch({ ...pick, isGit: false, makeRepo: true }, true)).toBe(true);
    expect(T.ownBranch({ ...pick, isGit: false, makeRepo: true }, false)).toBe(false);
    expect(T.ownBranch({ kind: "empty", path: "/x/new", name: "new" }, true)).toBe(true);
    expect(T.ownBranch(pick, false)).toBe(false);
    expect(T.ownBranch(null, true)).toBe(false);
  });


  it("GitHub issues and PRs is on when the project is on GitHub", () => {
    expect(T.defaultSources(pick)).toEqual(["github"]);
    expect(T.defaultSources({ ...pick, github: false })).toEqual([]);
    expect(T.defaultSources(null)).toEqual([]);
    expect(T.SOURCES.map((s) => s.label)).toEqual(["GitHub issues and PRs", "Shortcut", "Jira", "Linear"]);
  });

  it("a pick brings a skipped item back; none picked is not a skip; done items are left alone", () => {
    const steps = [
      { id: "github", done: false, skipped: false },
      { id: "tracker", done: false, skipped: true },
    ] as unknown as import("../api/types").SetupStatus["steps"];
    expect(T.sourceSteps(["github", "jira"], steps)).toEqual([{ step: "tracker", act: "unskip" }]);
    // newcomer judge 4, finding 6: Start used to skip GitHub and the tracker
    // the person never saw, and Finish setting up said "Skipped for now"
    expect(T.sourceSteps([], steps)).toEqual([]);
    const fresh = [
      { id: "github", done: false, skipped: false },
      { id: "tracker", done: false, skipped: false },
    ] as unknown as import("../api/types").SetupStatus["steps"];
    expect(T.sourceSteps([], fresh)).toEqual([]);
    const done = [{ id: "github", done: true, skipped: false }] as unknown as import("../api/types").SetupStatus["steps"];
    expect(T.sourceSteps([], done)).toEqual([]);
  });

  it("Start is one POST /api/instances: the task, the agent, the folder, the route", () => {
    const base = { task: " add a /health endpoint ", agent: "claude", git: true, plan: "none", name: "", skipFlag: "" };
    expect(T.startBody({ ...base, project: pick })).toEqual({
      prompt: "add a /health endpoint",
      plan: "none",
      program: "claude",
      repo_path: HOME + "/code/acme-api",
    });
    // An empty project: the folder is made, a git repo when git is there.
    expect(T.startBody({ ...base, project: { kind: "empty", path: "/x/new", name: "new" } })).toMatchObject({
      repo_path: "/x/new",
      create_folder: true,
      init_repo: true,
    });
    expect(T.startBody({ ...base, git: false, project: { kind: "empty", path: "/x/new", name: "new" } })).not.toHaveProperty("init_repo");
    // Not a repo: it works in the folder itself.
    expect(T.startBody({ ...base, project: { ...pick, isGit: false } })).toMatchObject({ in_place: true });
    // A typed name, a route, and "doesn't ask" (the agent's own flag, added to its defaults).
    expect(
      T.startBody({ ...base, project: pick, name: "health", plan: "ship", skipFlag: "--dangerously-skip-permissions" })
    ).toMatchObject({ title: "health", plan: "ship", extra_launch_args: ["--dangerously-skip-permissions"] });
    expect(T.startBody({ ...base, plan: "", project: pick }).plan).toBe("none");
    expect(TASK_SRC).toContain('api<Instance & { route?: { plan: string; flight?: string; error?: string } }>("/api/instances"');
    // The flag comes from the provider, never written here.
    expect(TASK_SRC).not.toContain("--dangerously");
  });

  it("the landing: Your first bird is flying, and what to do next", () => {
    expect(T.BIRD_TITLE).toBe("Your first bird is flying");
    expect(T.landingLine("Claude Code", "health-endpoint")).toBe(
      "Claude Code is working on health-endpoint. Keep working: Needs you tells you when it wants you."
    );
    // the one welcome card in the corner, not a toast (SPEC §10.1, T-085)
    expect(TASK_SRC).toContain("showWelcome({ agent: agentName(c.agent || made.program || \"\"), title: made.title });");
    expect(TASK_SRC).not.toContain("toastStore.show({");
    expect(TASK_SRC).toContain("selectSession(made.title)");
  });

  const view = (o: Partial<import("../components/firstrun/StepTask").StepTaskViewProps> = {}) =>
    renderToStaticMarkup(
      createElement(QueryClientProvider, { client: queryClient }, createElement(T.StepTaskBody, {
        task: "",
        onTask: noop,
        onEnter: noop,
        agent: "claude",
        project: pick,
        ownBranch: true,
        branch: "",
        name: "",
        onName: noop,
        noAsk: false,
        canSkipAsk: true,
        onAsk: noop,
        open: "",
        onOpen: noop,
        onAgent: noop,
        onProject: noop,
        sources: ["github"],
        onSource: noop,
        askIdentity: false,
        idName: "",
        idEmail: "",
        onIdName: noop,
        onIdEmail: noop,
        error: "",
        ...o,
      }))
    );

  it("the work box, then the three safe chips", () => {
    const html = view();
    expect(html).toContain('class="wb-box"');
    expect(html).toContain(`placeholder="${T.TASK_PLACEHOLDER}"`);
    expect(text(html)).toContain("Explain how this project fits together Find and fix a failing test Improve the README");
    expect(view({ task: "Improve the README" })).toMatch(/aria-pressed="true"[^>]*>(<[^>]+>)*Improve the README/);
  });

  it("an empty new project gets chips that make sense with no code yet (newcomer judge 5, finding 11)", () => {
    const html = view({ project: { kind: "empty", path: "/src/todo-app", name: "todo-app" } as never });
    expect(text(html)).toContain("Set up a starter app Add a README that says what this is for Ask me what to build, then plan it");
    expect(text(html)).not.toContain("Find and fix a failing test");
    expect(text(html)).not.toContain("Explain how this project fits together");
    expect(html).toContain(`placeholder="${T.EMPTY_PLACEHOLDER}"`);
    expect(T.chipsFor({ kind: "repo" } as never)).toBe(T.SAFE_CHIPS);
    expect(T.chipsFor(null)).toBe(T.SAFE_CHIPS);
  });

  it("the summary line: every part a button, and no route named (SPEC §10.1; wave 1.20, N12)", () => {
    const html = view({ branch: "health-endpoint" });
    expect(text(html)).toContain("Claude Code · in acme-api · new branch health-endpoint · asks before it acts " + T.SOURCES_LINE);
    expect(text(html)).not.toMatch(/route/i);
    const parts = html.match(/<button type="button" class="fr-part"/g) || [];
    expect(parts).toHaveLength(4);
    expect(text(view({ noAsk: true }))).toContain("doesn't ask");
    // Not a git project: said plainly, and a click goes back to the folder.
    expect(view({ ownBranch: false })).toMatch(/<button type="button" class="fr-part" title="Not a git project: the agent changes your files directly\.[^"]*">changes your files directly<\/button>/);
    expect(TASK_SRC).not.toContain("RoutePicker value=");
  });

  it("the name opens under the line", () => {
    expect(view()).not.toContain("fr-task-more");
    expect(view({ open: "name" })).toContain("fr-task-more");
  });

  it("an agent without a 'don't ask' flag can't be switched to it", () => {
    expect(view({ canSkipAsk: false })).toMatch(/disabled=""[^>]*>asks before it acts/);
  });

  it("work that comes in by itself: four chips, GitHub's on with a GitHub project", () => {
    const html = view();
    const t = text(html);
    expect(t).toContain(T.SOURCES_LINE + " GitHub issues and PRs Shortcut Jira Linear");
    expect(T.SOURCES_LINE).toBe("Later, tickets and pull requests can start work by themselves:");
    expect(html.match(/aria-pressed="true"/g)).toHaveLength(1);
  });

  it("the git name and email only when git doesn't know them", () => {
    expect(view()).not.toContain("fr-identity");
    const t = text(view({ askIdentity: true }));
    expect(t).toContain("Your name on commits");
  });

  it("tokens only: no colour or bespoke values in the step styles", () => {
    for (const css of [PROJECT_CSS, TASK_CSS]) {
      expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
      expect(css).not.toMatch(/rgba?\(/);
    }
  });
});

describe("Choose another folder… works like New's picker (newcomer judge 10, finding 6)", () => {
  it("Enter on the picked folder goes on; on another folder it picks that one first", () => {
    expect(P.folderEnter("/Users/me/code/webapp", "/Users/me/code/webapp", true)).toBe("next");
    expect(P.folderEnter("/Users/me/code/api", "/Users/me/code/webapp", true)).toBe("choose");
    expect(P.folderEnter("/Users/me/code/webapp", "", true)).toBe("choose");
    expect(P.folderEnter("/Users/me/code/webapp", "/Users/me/code/webapp", false)).toBe("choose");
  });

  it("one click picks (Continue lights) and the browser stays open; Enter is wired to Continue", () => {
    // The click: FolderBrowser's onSelect is the pick, not only the highlight.
    expect(PROJECT_SRC).toContain("onSelect={(p) => void choose(p)}");
    expect(PROJECT_SRC).toContain("if (r) onChoose(r);");
    // The step sets the pick without closing the panel, and hands Continue down.
    expect(PROJECT_SRC).toContain("onChoose={(r) => setPick(pickOf(r))}");
    expect(PROJECT_SRC).toContain("onNext={next}");
    expect(PROJECT_SRC).toContain('<div className="fr-browse" onKeyDown={onKeyDown}>');
    expect(PROJECT_SRC).toContain("if (folderEnter(path, picked, !!onNext) === \"next\") onNext?.();");
    // An older click's slow answer never lands over a newer one.
    expect(PROJECT_SRC).toContain("if (asked.current !== path) return null;");
  });

  it("a long path never widens the card: the path line and the browser may shrink", () => {
    expect(PROJECT_CSS).toMatch(/\.fr-browse \{\s*min-width: 0;\s*\}/);
    expect(PROJECT_CSS).toMatch(/\.fr-browse #repo-browser \{\s*min-width: 0;/);
    expect(NEW_CSS).toMatch(/\.rb-cwd \{[^}]*min-width: 0;/);
  });
});
