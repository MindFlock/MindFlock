/** A worker forked from a session (lib/newBlock: the tile menu's Start
 * worker — what is left of the Canvas's retired new-session card): the
 * defaults, the worker title, the fork's options and lineage keys, and the
 * body — through the New dialog's own builder and the same POST
 * /api/instances. */

import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.fn((..._args: unknown[]): Promise<unknown> => new Promise(() => {}));
vi.mock("../api/client", () => ({ api: (...a: unknown[]) => api(...a), ApiError: class extends Error {} }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { blockBody, defaultOptions, forkFields, forkOptions, postInstance, workerTitle } = await import("../lib/newBlock");

beforeEach(() => {
  api.mockClear();
});

describe("the create body", () => {
  it("starts as the New dialog's defaults: a worktree, the server's base, this device, no account or template", () => {
    expect(defaultOptions()).toEqual({
      profileId: "",
      profileModel: "",
      inPlace: false,
      baseBranch: "",
      baseRemote: false,
      template: "",
      provision: false,
      strategy: "worktree",
      initRepo: false,
      device: "",
    });
  });

  it("every option reaches the body through the New dialog's builder", () => {
    const body = blockBody({
      repo: "/code/app",
      prompt: "fix it",
      program: "claude",
      launchArgs: "--model opus --verbose",
      options: { ...defaultOptions(), profileId: "or", profileModel: "x/z", baseBranch: "origin/dev", baseRemote: true, template: "T" },
    });
    expect(body).toEqual({
      title: "",
      program: "claude",
      repo_path: "/code/app",
      prompt: "fix it",
      launch_args: ["--model", "opus", "--verbose"],
      profile_id: "or",
      profile_model: "x/z",
      init_repo: false,
      in_place: false,
      base_ref: "origin/dev",
      base_branch: "dev",
    });
    const inPlace = blockBody({ repo: "/code/app", prompt: "", program: "codex", launchArgs: "", options: { ...defaultOptions(), inPlace: true, baseBranch: "main" } });
    expect(inPlace).toMatchObject({ in_place: true, launch_args: [] });
    expect(inPlace).not.toHaveProperty("base_ref");
    // Another device signs in with its own accounts: none rides along.
    const away = blockBody({ repo: "/code/app", prompt: "", program: "claude", launchArgs: "", options: { ...defaultOptions(), device: "mac", profileId: "or" } });
    expect(away).not.toHaveProperty("profile_id");
  });
});

describe("a worker forked from a session", () => {
  it("a fork's body: the parent's repository, a worktree cut from its branch, parent + spawned, the worker title — POSTed like any other", async () => {
    const body = blockBody({
      repo: "/somewhere/else",
      prompt: "help r12",
      program: "claude",
      launchArgs: "",
      // In place and another device were picked before the fork: the fork wins.
      options: { ...defaultOptions(), inPlace: true, device: "mac", baseBranch: "dev" },
      title: "r12-w1",
      parent: { title: "r12", repo: "/code/app", branch: "mf/r12" },
    });
    expect(body).toEqual({
      title: "r12-w1",
      program: "claude",
      repo_path: "/code/app",
      prompt: "help r12",
      launch_args: [],
      init_repo: false,
      in_place: false,
      base_ref: "mf/r12",
      base_branch: "mf/r12",
      parent: "r12",
      spawned: true,
    });
    api.mockResolvedValueOnce({ title: "r12-w1" });
    await expect(postInstance(body, "")).resolves.toBe("r12-w1");
    expect(api).toHaveBeenCalledWith("/api/instances", { json: body });
    // On another device the same body goes there, and comes back namespaced.
    api.mockResolvedValueOnce({ title: "x" });
    await expect(postInstance({ title: "x" }, "mac")).resolves.toBe("mac::x");
    expect(String(api.mock.calls[1][0])).toContain("/api/instances");
    expect(String(api.mock.calls[1][0])).toContain("mac");
  });

  it("names the worker as spawn_session does: the lowest free <parent>-wN, slugged, at most 40 characters", () => {
    expect(workerTitle("r12", [])).toBe("r12-w1");
    expect(workerTitle("r12", ["r12-w1", "r12-w2", "r12-w4"])).toBe("r12-w3");
    expect(workerTitle("Fix the login!", [])).toBe("Fix-the-login-w1");
    expect(workerTitle("x".repeat(60), [])).toBe("x".repeat(40) + "-w1");
    expect(workerTitle("!!!", [])).toBe("worker-1");
  });

  it("a fork is a worktree on this device based on the parent's branch, and carries parent + spawned", () => {
    const o = { ...defaultOptions(), inPlace: true, provision: true, strategy: "clone", initRepo: true, device: "mac", baseBranch: "dev", baseRemote: true, template: "T" };
    expect(forkOptions(o, { branch: "mf/r12" })).toEqual({
      ...o,
      inPlace: false,
      provision: false,
      strategy: "worktree",
      initRepo: false,
      device: "",
      baseBranch: "mf/r12",
      baseRemote: false,
    });
    expect(forkFields({ title: "r12" })).toEqual({ parent: "r12", spawned: true });
  });
});
