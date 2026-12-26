/** The UI surfaces for auth profiles: Settings → Accounts, the New dialog's
 * account and model pickers, and the pane header's account-swap chip.
 *
 * Moved from tests/unit/test_frontend_accounts.py, which grepped the built
 * bundle. The routes these call are a backend contract and stay pinned there;
 * here: the screen is registered, the pickers and the chip are wired, and the
 * chip's copy promises what is actually true. */

import { describe, expect, it } from "vitest";
import type { AuthProfile } from "../api/types";
import { accountRows, swapLabel } from "../lib/accountRows";
import { ALL_CODE, attr, src, squash, tagsWith, tagsWithId } from "./sourceText";

const SETTINGS = src("components/settings/SettingsDialog.tsx");
const AGENT_ACCOUNT = src("components/dialogs/newSession/AgentAccount.tsx");
const CHIP = src("components/grid/AccountChip.tsx");

describe("Settings → Accounts", () => {
  it("is a registered screen", () => {
    // The screen KEY, not the word "Accounts" — that appeared in the app before
    // this feature existed, so asserting on it proves nothing.
    expect(SETTINGS).toContain('{ key: "accounts", label: "Accounts",');
  });
});

describe("the New dialog's account picker", () => {
  it("is a Picker, with a way to manage accounts in Settings", () => {
    const picker = tagsWithId(AGENT_ACCOUNT, "new-account");
    expect(picker.map((t) => t.name)).toEqual(["Picker"]);
    expect(attr(picker[0], "label")).toBe("Account");
    // The unset option must NAME the fallback; "App default" alone is not the
    // assertion to make (it predates the feature) — key on the picker's own
    // affordance instead.
    const manage = tagsWithId(AGENT_ACCOUNT, "new-account-manage");
    expect(manage).toHaveLength(1);
    expect(attr(manage[0], "title")).toBe("Manage accounts in Settings");
  });

  it("has a per-session model field that rides along as profile_model", () => {
    // With an OpenRouter/key account the model is the choice that matters.
    expect(tagsWithId(AGENT_ACCOUNT, "new-account-model").length).toBeGreaterThan(0);
    expect(src("lib/newSessionSubmit.ts")).toContain(
      "if (profileModel.trim()) body.profile_model = profileModel.trim();"
    );
    // A no-route agent/account combination warns instead of silently
    // launching on the CLI's own login.
    expect(AGENT_ACCOUNT).toContain("has no route for");
  });
});

describe("the pane header's account-swap chip", () => {
  it("is a chip whose rows are styled, hoverable rows", () => {
    expect(tagsWith(CHIP, "className", "tok usage-trigger acct-chip")).toHaveLength(1);
    // The rows are ui/Menu rows (T-024): they answer the pointer and the
    // keys like every menu, the account in use checked.
    expect(CHIP).toContain("<Menu");
    expect(CHIP).toContain("checked: row.current,");
    expect(CHIP).toContain("onSelect: () => void swap(row.id),");
  });

  it("offers the inherit row a session following the app default must keep", () => {
    // Without it the only clickable row for such a session pins it to whatever
    // the default currently resolves to: the menu's one lossy misclick.
    const profiles = [{ id: "work", label: "Work" }] as AuthProfile[];
    const rows = accountRows("", "work", profiles);
    expect(rows[0]).toEqual({ id: "", label: "App default (Work)", current: true });
    expect(swapLabel("", profiles)).toBe("the app default account");
    expect(CHIP).toContain("accountRows(");
  });

  it("explains the per-account conversation truthfully", () => {
    // A window keeps one thread per identity — never the older, wrong claim
    // that a swap resumes whatever conversation happened to be open.
    // The toast after a swap says which: the one left, or a fresh one.
    expect(squash(CHIP)).toContain('" — resuming its conversation"');
    expect(squash(CHIP)).toContain('" — starting a fresh conversation"');
    expect(ALL_CODE).not.toContain("conversations live per account");
  });
});

describe("adding an account (polish pass 3, area c)", () => {
  it("makes the id from the label when it is left empty", async () => {
    const { accountId } = await import("../components/settings/screens/Accounts");
    // A newcomer types a label and leaves the id alone — that used to fail
    // with "id must be lowercase letters/digits/-/_ (max 64)".
    expect(accountId("", "Work laptop")).toBe("work-laptop");
    expect(accountId("", "  My Claude (personal) ")).toBe("my-claude-personal");
    expect(accountId("Mine", "Work")).toBe("mine"); // a typed id wins
    expect(accountId("", "")).toBe("");
    expect(accountId("", "x".repeat(80))).toHaveLength(64);
  });

  it("names agents by product, not CLI id", () => {
    // Accounts & limits (T-073): the cards and the API keys form.
    const keys = src("components/settings/screens/accounts/ApiKeysCard.tsx");
    expect(keys).toContain("label: agentName(a), logo:");
    const model = src("components/settings/screens/accounts/accountsModel.ts");
    expect(model).toContain('const agent = p.provider ? agentName(p.provider) : "any agent";');
    expect(model).toContain("name: agentName(pool.agent)");
    expect(keys).not.toContain('<span className="set-label">Id</span>');
  });
});
