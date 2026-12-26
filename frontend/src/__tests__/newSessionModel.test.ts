/** The New dialog's Model picker: pick Fable / Opus / Sonnet / Haiku for the
 * chosen agent, or leave it on Default — which sends NO `profile_model`, so the
 * CLI runs on whatever it normally uses. The choices come from the providers
 * API (`models`), never from a list of Claude names in the UI. */

import { describe, expect, it } from "vitest";
import {
  agentModelChoices,
  effectiveProfileId,
  modelLabel,
} from "../components/dialogs/newSession";
import { newSessionSubmit, type NewSessionSubmitCtx } from "../lib/newSessionSubmit";
import { code, tagsWithId } from "./sourceText";

const PROVIDERS = [
  { name: "claude", models: ["fable", "opus", "sonnet", "haiku"] },
  { name: "codex", models: [] },
  { name: "aider" },
];

describe("agentModelChoices", () => {
  it("offers the agent's own models, in the server's order", () => {
    expect(agentModelChoices(PROVIDERS, "claude", "")).toEqual(["fable", "opus", "sonnet", "haiku"]);
  });

  it("offers nothing for a CLI without models (or an older server)", () => {
    expect(agentModelChoices(PROVIDERS, "codex", "")).toEqual([]);
    expect(agentModelChoices(PROVIDERS, "aider", "")).toEqual([]);
    expect(agentModelChoices(PROVIDERS, "nope", "")).toEqual([]);
  });

  it("keeps the picker under a login-dir account, drops it under a key account", () => {
    // A Claude login account still takes ANTHROPIC_MODEL; a key / OpenRouter
    // account names its own models (its own Model row) — one field, not two.
    expect(agentModelChoices(PROVIDERS, "claude", "account")).toHaveLength(4);
    expect(agentModelChoices(PROVIDERS, "claude", "api_key")).toEqual([]);
    expect(agentModelChoices(PROVIDERS, "claude", "openrouter")).toEqual([]);
  });
});

describe("effectiveProfileId", () => {
  it("inherits the app default, and 'default' means no account", () => {
    expect(effectiveProfileId("", "work")).toBe("work");
    expect(effectiveProfileId("", undefined)).toBe("");
    expect(effectiveProfileId("default", "work")).toBe("");
    expect(effectiveProfileId("home", "work")).toBe("home");
  });
});

describe("modelLabel", () => {
  it("capitalises the family for display only", () => {
    expect(modelLabel("opus")).toBe("Opus");
    expect(modelLabel("")).toBe("");
  });
});

/** buildBody with everything but the model held at a plain session. */
function body(profileId: string, profileModel: string) {
  const noop = () => {};
  const ctx = {
    title: "t",
    repoPath: "/home/me/app",
    prompt: "",
    program: "claude",
    planFirst: false,
    planOk: false,
    launchArgs: "",
    profileId,
    profileModel,
    strategy: "",
    inPlace: false,
    initRepo: false,
    provision: false,
    baseBranch: "",
    baseIsRemote: false,
    continueOn: "",
    activeTemplate: "",
    maxPieces: 1,
    splitLimit: 1,
    runMode: false,
    splitOn: false,
    laneNeedsWorktree: false,
    newFolderBlocked: "",
    provisionBlocked: "",
    draft: {},
    laneAtPress: { current: { lane: "", askFirst: false } },
    deviceRef: { current: "" },
    failedReopen: { current: false },
    submitArmAt: { current: 0 },
    setError: noop,
    setPlanError: noop,
    setPromptOpen: noop,
    setPage: noop,
    planFolderDo: noop,
    closeDialog: noop,
  } as unknown as NewSessionSubmitCtx;
  return newSessionSubmit(ctx).buildBody({
    title: "t",
    repoPath: "/home/me/app",
    prompt: "",
    inPlace: false,
    initRepo: false,
    provisioned: false,
  });
}

describe("the create body", () => {
  it("carries a picked model with no account at all", () => {
    expect(body("", "opus").profile_model).toBe("opus");
  });

  it("sends no profile_model key on Default", () => {
    expect("profile_model" in body("", "")).toBe(false);
    expect("profile_model" in body("work", "  ")).toBe(false);
  });

  it("still carries a key account's model", () => {
    const b = body("or", "anthropic/claude-sonnet-4.5");
    expect(b.profile_id).toBe("or");
    expect(b.profile_model).toBe("anthropic/claude-sonnet-4.5");
  });
});

describe("the picker in the form", () => {
  it("is one Picker whose first row is Default", () => {
    const tags = tagsWithId(code("components/dialogs/newSession/AgentAccount.tsx"), "new-model");
    expect(tags.map((t) => t.name)).toEqual(["Picker"]);
    expect(tags[0].text).toMatch(/items=\{\[\s*\{ id: "", label: accountPin/);
    expect(code("components/dialogs/newSession/AgentAccount.tsx")).toContain(
      "\"Default (agent's own)\""
    );
  });

  it("is fed from the providers API, not a hardcoded list", () => {
    const dialog = code("components/dialogs/NewSessionDialog.tsx");
    expect(dialog).toContain("agentModelChoices(providers, canonAgent(program)");
    for (const name of ["\"fable\"", "\"opus\"", "\"sonnet\"", "\"haiku\""])
      expect(code("components/dialogs/newSession/AgentAccount.tsx")).not.toContain(name);
  });

  it("forgets the pick when the agent changes", () => {
    const dialog = code("components/dialogs/NewSessionDialog.tsx");
    const setAgent = dialog.slice(dialog.indexOf("const setAgent = useCallback"));
    expect(setAgent.slice(0, setAgent.indexOf("}, []);"))).toContain('setProfileModel("")');
  });
});
