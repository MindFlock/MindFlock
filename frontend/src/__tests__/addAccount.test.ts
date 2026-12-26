/** Add an account (T-118, SPEC §9.4): the three steps, the identity
 * readout, the same-account refusal, an abandoned sign-in handed to the
 * server's cleanup, and the profile login watch the sign-in window shares.
 * No real account is touched: the API is mocked. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { AuthProfile } from "../api/types";
import { src } from "./sourceText";

const calls: Array<[string, unknown]> = [];
vi.mock("../api/client", () => ({
  api: vi.fn(async (path: string, opts?: unknown) => {
    calls.push([path, opts]);
    return {};
  }),
  ApiError: class extends Error {},
}));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const A = await import("../components/settings/screens/accounts/AddAccount");
const S = await import("../components/dialogs/AgentSignIn");

const ADD = src("components/settings/screens/accounts/AddAccount.tsx");
const SIGNIN = src("components/dialogs/AgentSignIn.tsx");
const SCREEN = src("components/settings/screens/Accounts.tsx");

describe("the readout", () => {
  it("says who signed in, as SPEC §9.4 writes it", () => {
    expect(S.identityLine({ email: "you@company.com", plan: "Team plan" })).toBe("you@company.com · Team plan");
    expect(S.identityLine({ email: "you@company.com", plan: "" })).toBe("you@company.com");
    expect(S.identityLine(null)).toBe("");
    expect(A.signInStatus({ signed_in: true, identity: { email: "you@company.com", plan: "Team plan" } })).toEqual({
      kind: "ok",
      text: "Signed in as you@company.com · Team plan",
    });
  });

  it("refuses a second sign-in of one account in the spec's words", () => {
    const s = A.signInStatus({ signed_in: true, identity: { email: "me@x.com", plan: "" }, same_account_as: ["Personal"] });
    expect(s.kind).toBe("same");
    expect(s.text).toBe("That's the same account as Personal, so it adds no room. Sign in with a different one.");
  });

  it("waits until the sign-in lands", () => {
    expect(A.signInStatus(null)).toEqual({ kind: "wait", text: "Waiting for you to sign in…" });
  });
});

describe("when a sign-in has landed", () => {
  const out = { signed_in: false, identity: null };
  const me = { signed_in: true, identity: { email: "me@x.com", plan: "Pro plan" } };
  it("a new login lands; an unchanged one does not", () => {
    expect(S.loginLanded(out, me)).toBe(true);
    expect(S.loginLanded(null, me)).toBe(true);
    expect(S.loginLanded(out, out)).toBe(false);
    expect(S.loginLanded(me, me)).toBe(false); // Sign in again: same login still there
  });
  it("signing in again as someone else lands", () => {
    expect(S.loginLanded(me, { signed_in: true, identity: { email: "work@x.com", plan: "" } })).toBe(true);
  });
  it("a Keychain login with an identity counts as signed in", () => {
    expect(S.loginLanded(out, { signed_in: null, identity: { email: "me@x.com", plan: "" } })).toBe(true);
  });
  it("the window watches the account's own folder, not the CLI's login", () => {
    expect(SIGNIN).toContain('"/api/connections/accounts"');
    expect(SIGNIN).toContain("return profile ? !!account : signedIn;");
  });
});

describe("the steps", () => {
  it("are Name, Sign in, Place in order", () => {
    expect(A.stepLine("name")).toBe("Step 1 of 3 · Name");
    expect(A.stepLine("signin")).toBe("Step 2 of 3 · Sign in");
    expect(A.stepLine("order")).toBe("Step 3 of 3 · Place in order");
  });

  it("names the account from what was typed, uniquely", () => {
    expect(A.newAccountId("Work", [])).toBe("work");
    expect(A.newAccountId("Work", ["work"])).toBe("work-2");
    expect(A.newAccountId("Work", ["work", "work-2"])).toBe("work-3");
    expect(A.newAccountId("!!!", [])).toBe("");
    expect(A.newAccountId("default", [])).toBe("default-2"); // reserved by the server
  });

  it("refuses an empty or taken name", () => {
    const have: AuthProfile[] = [{ id: "personal", label: "Personal", kind: "account", provider: "claude" }];
    expect(A.nameProblem("", "claude", have)).toBe("Give the account a name.");
    expect(A.nameProblem("personal", "claude", have)).toBe("There's already an account named Personal.");
    expect(A.nameProblem("Personal", "codex", have)).toBe("");
    expect(A.nameProblem("Work", "claude", have)).toBe("");
  });

  it("moves the new account in the order", () => {
    expect(A.moveInOrder(["default", "work"], "work", -1)).toEqual(["work", "default"]);
    expect(A.moveInOrder(["work", "default"], "work", -1)).toEqual(["work", "default"]);
    expect(A.moveInOrder(["a", "work", "b"], "work", 1)).toEqual(["a", "b", "work"]);
  });

  it("opens on step 1 in the ui Dialog, size M", () => {
    const html = renderToStaticMarkup(createElement(A.AddAccount, { onClose: () => {} }));
    expect(html).toContain("ui-dlg-m");
    expect(html).toContain("Add an account");
    expect(html).toContain("Step 1 of 3 · Name");
    expect(html).toContain('id="add-acct-name"');
    expect(html).toContain("Logins are never copied.");
    // Opened from an agent's card, it does not ask whose account it is.
    const fixed = renderToStaticMarkup(createElement(A.AddAccount, { agent: "codex", onClose: () => {} }));
    expect(fixed).not.toContain("Whose account this is");
  });
});

describe("wiring", () => {
  it("the login runs in the account's folder, under Show sign-in details", () => {
    expect(ADD).toContain("loginTerminalPath(agent, profileId)");
    expect(ADD).toContain("Show sign-in details");
    expect(ADD).toContain("Copy sign-in link");
    expect(ADD).toMatch(/hidden=\{!detailsOpen\}/); // mounted while hidden: the login keeps running
  });

  it("an abandoned sign-in asks the server to remove the account", async () => {
    expect(ADD).toContain("closeLoginTerminal(p.agent, p.id, discard)");
    expect(ADD).toContain("closeLoginTerminal(p.agent, p.id, true)"); // on unmount too
    expect(ADD).toContain("navigator.sendBeacon(loginClosePath(p.agent, p.id, true))"); // and a closed tab
    expect(S.loginClosePath("codex", "w", true)).toBe("/api/providers/codex/login-close?profile=w&discard=1");
    calls.length = 0;
    await S.closeLoginTerminal("claude", "work", true);
    expect(calls[0][0]).toBe("/api/providers/claude/login-close?profile=work&discard=1");
    calls.length = 0;
    await S.closeLoginTerminal("claude", "work");
    expect(calls[0][0]).toBe("/api/providers/claude/login-close?profile=work");
  });

  it("Copy sign-in link reads the terminal's link from the server", async () => {
    calls.length = 0;
    await S.signInLink("codex", "w");
    expect(calls[0][0]).toBe("/api/providers/codex/login-link?profile=w");
  });

  it("the order is saved through the pool", () => {
    expect(ADD).toContain('"/api/settings/auth-profiles/pools/" + encodeURIComponent(agent)');
  });

  it("Accounts opens it from each agent's card; its own form is for keys", () => {
    expect(SCREEN).toContain('id="acct-add-signin"');
    expect(SCREEN).toContain("<AddAccount agent={adding || undefined}");
    expect(src("components/settings/screens/accounts/PoolCard.tsx")).toContain("onClick={() => onAdd(agent)}");
    const keys = src("components/settings/screens/accounts/ApiKeysCard.tsx");
    expect(keys).toContain("kind: source");
    const model = src("components/settings/screens/accounts/accountsModel.ts");
    const sources = model.slice(model.indexOf("export const KEY_SOURCES"), model.indexOf("] as const;", model.indexOf("export const KEY_SOURCES")));
    expect(sources).toContain('value: "api_key"');
    expect(sources).not.toContain('value: "account"');
  });
});
