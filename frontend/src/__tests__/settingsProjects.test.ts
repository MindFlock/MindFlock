/** Settings › a project's page (T-068, SPEC §9.3 PROJECTS).
 *
 * Pinned here:
 *  - acme-api's page with a base branch of its own and Ship it as its route
 *    shows both, each with "Project: acme-api", and the nav counts 2;
 *  - the page's cards, in SPEC order, with T-177's "When you say it looks
 *    good" kept first in PROJECT_CARDS (not drawn in this build);
 *  - a value the page clears leaves the map (absent = your default);
 *  - New starts on the project's route, else on your default. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

vi.mock("../api/client", () => ({ api: vi.fn(() => new Promise(() => {})), ApiError: class extends Error {} }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const P = await import("../components/settings/screens/Project");
const { REPOS_KEY } = await import("../components/settings/SettingsNav");
const { SettingsCtx } = await import("../components/settings/useSettings");
const { routeForNew } = await import("../lib/projectRoute");
const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");

const REPO = "acme/acme-api";
const SETTINGS: Record<string, Record<string, unknown>> = {
  repository: {
    default_route: "",
    repo_branches: { [REPO]: { base_branch: "develop" } },
    repo_routes: { [REPO]: "p_ship" },
  },
  github: { repo_settings: {}, issue_repo_settings: {} },
};
const get = (g: string, f: string) => SETTINGS[g]?.[f];

function render(settings = SETTINGS): string {
  const client = new QueryClient();
  client.setQueryData(REPOS_KEY, [
    {
      repo: REPO,
      base: { branch: "develop", source: "repo", why: "develop · this repo's own", note: "", error: "" },
      pr: { branch: "develop", source: "repo", why: "develop", note: "", error: "" },
    },
  ]);
  client.setQueryData(["flight-plans"], [{ id: "p_ship", name: "Ship it", steps: [] }]);
  const model = {
    settings,
    status: "ready",
    reload: async () => {},
    saveField: async () => true,
    saveGroup: async () => true,
    saveGroups: async () => true,
    get: (g: string, f: string) => settings[g]?.[f],
  };
  const g = globalThis as Record<string, unknown>;
  g.document ??= { documentElement: { getAttribute: () => null }, getElementById: () => null };
  g.window ??= {};
  return renderToStaticMarkup(
    createElement(
      QueryClientProvider,
      { client },
      createElement(SettingsCtx.Provider, { value: model as never }, createElement(P.ProjectScreen, { repo: REPO }))
    )
  );
}

const cardTitles = (html: string) => [...html.matchAll(/class="ui-card-title">([^<]*)</g)].map((m) => m[1]);

describe("acme-api's page", () => {
  const html = render();

  it("draws its cards in SPEC order", () => {
    expect(cardTitles(html)).toEqual(["When you say it looks good", "Branches", "Default route", "Agent", "Incoming", "Verify", "Where it runs", "Worktree setup"]);
  });

  it("leads with what the button on a check card does here (T-177)", () => {
    expect(P.PROJECT_CARDS[0]).toBe("looks-good");
    expect(html.indexOf("When you say it looks good")).toBeLessThan(html.indexOf("Branches"));
  });

  it("shows its base branch override with the project chip", () => {
    expect(html).toMatch(/id="repository.repo_branches"[\s\S]*?Base branch[\s\S]*?Project: acme-api[\s\S]*?value="develop"/);
  });

  it("shows Default route: Ship it with the project chip", () => {
    expect(html).toMatch(/id="repository.repo_routes"[\s\S]*?Default route[\s\S]*?Project: acme-api[\s\S]*?Ship it/);
  });

  it("a row with nothing of its own says your default and has no chip", () => {
    const agent = html.slice(html.indexOf('id="project-pr-agent"'), html.indexOf('id="project-issue-agent"'));
    expect(agent).toContain("Your default");
    expect(agent).not.toContain("Project: ");
  });

  it("Worktree setup is a card with its three rows", () => {
    for (const id of ["repository.worktree_setup", "project-worktree-copy", "project-worktree-deps"]) expect(html).toContain('id="' + id + '"');
  });
});

describe("the count", () => {
  it("acme-api has 2 overrides: base branch and Default route", () => {
    const o = P.projectOverrides(get, REPO);
    expect(o.map((x) => x.label)).toEqual(["Base branch", "Default route"]);
    expect(P.overridesWords(o.length)).toBe("2 overrides");
  });

  it("matches the repo whatever its spelling, and counts nothing for another", () => {
    expect(P.projectOverrides(get, "ACME/ACME-API")).toHaveLength(2);
    expect(P.projectOverrides(get, "acme/acme-web")).toEqual([]);
    expect(P.overridesWords(0)).toBe("");
    expect(P.overridesWords(1)).toBe("1 override");
  });

  it("counts a field of each per-project map and Verify's list", () => {
    const s: Record<string, Record<string, unknown>> = {
      github: { repo_settings: { [REPO]: { agent: "codex", min_age_minutes: 30 } }, issue_repo_settings: {} },
      repository: {
        verify_repos: [REPO],
        worktree_setup: { [REPO]: { setup_commands: ["make db"], copy_untracked: [] } },
      },
    };
    const o = P.projectOverrides((g, f) => s[g]?.[f], REPO);
    expect(o.map((x) => x.id + ":" + x.key)).toEqual([
      "github.repo_settings:agent",
      "github.repo_settings:min_age_minutes",
      "repository.worktree_setup:setup_commands",
      "repository.verify_repos:",
    ]);
  });

  it("the nav says it beside the project's name", () => {
    const nav = code("components/settings/SettingsNav.tsx");
    expect(nav).toMatch(/data-overrides=\{r\.repo\}[\s\S]*?overridesWords\(overrides\(r\.repo\)\)/);
  });
});

describe("saving", () => {
  it("a cleared value leaves the map; a set one lands under the key it had", () => {
    expect(P.withEntry({ "Acme/Acme-API": "p1", other: "p2" }, REPO, "")).toEqual({ other: "p2" });
    expect(P.withEntry({ "Acme/Acme-API": "p1" }, REPO, "p3")).toEqual({ "Acme/Acme-API": "p3" });
    expect(P.withEntry({}, REPO, { base_branch: "main" })).toEqual({ [REPO]: { base_branch: "main" } });
    expect(P.withEntry({ [REPO]: { a: 1 } }, REPO, {})).toEqual({});
  });

  it("a blank key leaves the block", () => {
    expect(P.withKey({ base_branch: "develop", pr_base_branch: "main" }, "pr_base_branch", "")).toEqual({ base_branch: "develop" });
    expect(P.withKey({ setup_commands: ["x"] }, "setup_commands", [])).toEqual({});
  });
});

describe("New", () => {
  it("starts on the project's route, else on your default", () => {
    expect(routeForNew("p_ship", "p_other")).toBe("p_ship");
    expect(routeForNew("", "p_other")).toBe("p_other");
    expect(routeForNew("", undefined)).toBeUndefined();
  });

  it("asks for the folder's route and preselects through it", () => {
    const dlg = code("components/dialogs/NewSessionDialog.tsx");
    expect(dlg).toMatch(/= useProjectRoute\(open, repoPath, dapi\)/);
    expect(dlg).toMatch(/defaultRouteFor\(routeForNew\(projectRoute, config\?\.default_route\), plans\.data\)/);
    expect(code("lib/projectRoute.ts")).toContain('"/api/repos/project?path="');
  });
});
