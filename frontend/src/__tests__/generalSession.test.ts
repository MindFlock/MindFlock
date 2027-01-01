/** General sessions ("Ask or do anything on this computer") and the place
 * guess, in the web UI:
 *
 *  - the action table leaves every git / PR / route verb out for a General
 *    session, and offers Move to repo… instead
 *  - the New form's create body for General is `general: true` with no folder
 *    and no workspace fields
 *  - lib/placeGuess: when to ask, which chips, which one is selected, when the
 *    guess may move the form */

/// <reference types="vite/client" />
import { describe, expect, it } from "vitest";
import type { Caps, Instance } from "../api/types";
import { code } from "./sourceText";

const { actionCtx, sessionAction } = await import("../lib/sessionActionTable");
const { newSessionSubmit } = await import("../lib/newSessionSubmit");
const { fastTrackStep, nextStep, resetStep } = await import("../lib/stage");
const P = await import("../lib/placeGuess");
const { moveRepoChatLine, moveRepoBlockReason, moveRepoChips } = await import("../components/dialogs/MoveToRepoDialog");

const CAPS: Caps = { git: true, tailscale: true, ticketing: true, github: true };
const ctx = (o: Partial<Instance>) =>
  actionCtx("s", {
    inst: { title: "s", status: "ready", branch: "b", path: "/p", started: true, ...o } as Instance,
    caps: CAPS,
    ideName: "Cursor",
    hidden: false,
  });

describe("a General session's actions", () => {
  const general = ctx({ general: true, in_place: true, git_repo: false, branch: "" });
  const repoRow = ctx({ general: false, in_place: false, git_repo: true });

  it("has no git, PR or route verbs — they are left out, not broken", () => {
    for (const id of ["commit", "push", "pr", "merge", "diff", "map", "branch", "duplicate", "fastTrack", "move"] as const)
      expect([id, sessionAction(id).enabled(general)]).toEqual([id, false]);
    // …which an ordinary repo session still has
    for (const id of ["diff", "map", "branch"] as const) expect([id, sessionAction(id).enabled(repoRow)]).toEqual([id, true]);
  });

  it("offers Move to repo…, which opens its dialog", () => {
    const a = sessionAction("moveToRepo");
    expect(a.enabled(general)).toBe(true);
    expect(a.label).toBe("Move to repo…");
    expect(a.enabled(ctx({ general: true, status: "loading" }))).toBe(false);
    expect(a.enabled(ctx({ general: true, peer_share: true } as Partial<Instance>))).toBe(false);
  });

  it("has no guided step, reset or fast-track button", () => {
    const inst = { title: "s", status: "ready", general: true, in_place: true, stage: "pushed" } as Partial<Instance>;
    expect(nextStep(inst)).toBeNull();
    expect(resetStep(inst)).toBeNull();
    expect(fastTrackStep(inst)).toBeNull();
  });
});

describe("the New form's create body", () => {
  const build = (general: boolean) =>
    newSessionSubmit({
      title: "",
      repoPath: "/home/me/app",
      general,
      prompt: "",
      program: "claude",
      planFirst: false,
      planOk: false,
      launchArgs: "",
      profileId: "",
      profileModel: "",
      strategy: "worktree",
      inPlace: false,
      initRepo: false,
      provision: false,
      baseBranch: "",
      baseIsRemote: false,
      continueOn: "",
      activeTemplate: "",
      maxPieces: 3,
      splitLimit: 5,
      runMode: false,
      splitOn: false,
      laneNeedsWorktree: false,
      newFolderBlocked: "",
      provisionBlocked: "",
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
    } as any).buildBody;

  it("General: general true, no folder, no workspace fields", () => {
    const body = build(true)({
      title: "",
      repoPath: "/home/me/app",
      prompt: "how big is my disk?",
      inPlace: true,
      initRepo: true,
      provisioned: true,
      baseBranch: "main",
      general: true,
    });
    expect(body.general).toBe(true);
    expect(body.repo_path).toBe("");
    expect(body.prompt).toBe("how big is my disk?");
    for (const k of ["in_place", "init_repo", "provisioned", "workspace_strategy", "base_ref", "base_branch"])
      expect([k, k in body]).toEqual([k, false]);
  });

  it("a repo session is unchanged: no general key", () => {
    const body = build(false)({ title: "", repoPath: "/home/me/app", prompt: "fix it", inPlace: false, initRepo: false, provisioned: false });
    expect("general" in body).toBe(false);
    expect(body.repo_path).toBe("/home/me/app");
    expect(body.in_place).toBe(false);
  });
});

describe("lib/placeGuess", () => {
  const repoGuess: import("../lib/placeGuess").PlaceGuess = {
    kind: "repo",
    path: "/home/me/MindFlock/app",
    name: "app",
    why: "“mindflock” is named in the prompt",
    confident: true,
    alternatives: [
      { kind: "repo", path: "/home/me/voice-lab", name: "voice-lab", why: "like “whisper model”" },
      { kind: "general", path: "", name: "General", why: "" },
      { kind: "repo", path: "/home/me/MindFlock/app", name: "app", why: "dup" },
    ],
  };

  it("asks only once the task says something", () => {
    expect(P.shouldGuess("")).toBe(false);
    expect(P.shouldGuess("hi")).toBe(false);
    expect(P.shouldGuess("fix the mindflock new dialog")).toBe(true);
  });

  it("chips: General first, then the guess (marked, with its why), then its alternatives — each once", () => {
    const chips = P.placeChips(repoGuess);
    expect(chips.map((c) => c.label)).toEqual(["General", "app", "voice-lab"]);
    expect(chips[1].guessed).toBe(true);
    expect(chips[1].why).toBe("“mindflock” is named in the prompt");
    // not the guess: General says what it is
    expect(chips[0].why).toBe(P.GENERAL_SAYS);
    // with no answer yet there is still the General choice
    expect(P.placeChips(null).map((c) => c.kind)).toEqual(["general"]);
  });

  it("a General guess marks the General chip with its why", () => {
    const chips = P.placeChips({ kind: "general", path: "", name: "General", why: "a general question", confident: true, alternatives: [] });
    expect(chips[0]).toMatchObject({ kind: "general", guessed: true, why: "a general question" });
  });

  it("the selected chip follows the form: General, or the repo whose path is the folder", () => {
    const chips = P.placeChips(repoGuess);
    expect(P.selectedChip(chips, true, "/whatever")?.kind).toBe("general");
    expect(P.selectedChip(chips, false, "/home/me/voice-lab/")?.label).toBe("voice-lab");
    expect(P.selectedChip(chips, false, "/elsewhere")).toBeUndefined();
  });

  it("the guess moves the form only while nobody picked a place, and General only when sure", () => {
    expect(P.guessMayApply(false, repoGuess)).toBe(true);
    expect(P.guessMayApply(true, repoGuess)).toBe(false);
    expect(P.guessMayApply(false, null)).toBe(false);
    const sure = { kind: "general" as const, path: "", name: "General", why: "a general question", confident: true, alternatives: [] };
    expect(P.guessMayApply(false, sure)).toBe(true);
    expect(P.guessMayApply(false, { ...sure, confident: false })).toBe(false);
  });
});

describe("Move to repo… says what happens to the chat", () => {
  it("Claude and Codex carry the conversation; others start fresh on a summary", () => {
    expect(moveRepoChatLine("claude")).toContain("same conversation");
    expect(moveRepoChatLine("codex")).toContain("same conversation");
    expect(moveRepoChatLine("aider")).toContain("summary of the chat");
  });

  it("Move stays off until a repo is picked", () => {
    expect(moveRepoBlockReason("")).not.toBe("");
    expect(moveRepoBlockReason("/home/me/app")).toBe("");
  });

  it("never suggests the repo the session is in (newcomer judge 5, finding 8)", () => {
    const repo = (name: string) => ({ kind: "repo" as const, path: "/src/" + name, name, why: "like it", confident: false, alternatives: [] });
    const guess = { ...repo("acme-api"), alternatives: [repo("acme-web"), repo("acme-docs"), repo("acme-ios")] };
    // The row's repo is its name; a path works too.
    expect(moveRepoChips(guess, "acme-api").map((c) => c.label)).toEqual(["acme-web", "acme-docs", "acme-ios"]);
    expect(moveRepoChips(guess, "/src/acme-api").map((c) => c.label)).toEqual(["acme-web", "acme-docs", "acme-ios"]);
    expect(moveRepoChips(guess, "/src/acme-api/").map((c) => c.label)).not.toContain("acme-api");
    // A General session (no repo): every guess is offered, at most three.
    expect(moveRepoChips(guess, "").map((c) => c.label)).toEqual(["acme-api", "acme-web", "acme-docs"]);
    const src = code("components/dialogs/MoveToRepoDialog.tsx");
    expect(src).toContain("const first = moveRepoChips(g, here)[0];");
    expect(src).toContain("const repos = moveRepoChips(guess, here);");
  });
});

describe("a General session's tile head answers the branch slot's question", () => {
  it("says no repo where a branch goes, with the Where row's words in its tooltip", () => {
    // A bare "General" there read like a branch of that name (whole-day walk).
    expect(P.GENERAL_SLOT).toBe("no repo");
    expect(P.GENERAL_TIP).toBe("General: ask or do anything on this computer — no repo, no branch, a folder of its own");
    const pane = code("components/grid/Pane.tsx");
    expect(pane).toContain("branch={inst.general ? GENERAL_SLOT : displayBranch(inst)}");
    expect(pane).toContain("sub: [inst.general ? GENERAL_SLOT : displayBranch(inst),");
    expect(pane).toContain("(inst.general ? GENERAL_TIP : inst.branch || title) +");
    expect(pane).not.toContain('inst.general ? "General"');
  });
});
