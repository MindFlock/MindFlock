/** Settings → Accounts: what a CLI account shares with the real CLI home, the
 * copied-login warning and the history option (backend
 * providers/profile_home.py, GET/POST /api/connections/accounts). */

import { describe, expect, it } from "vitest";
import type { AccountHome } from "../api/types";
import {
  copiedLoginWarning,
  homeSummary,
  LIMIT_SWAP_LABELS,
  shortHome,
} from "../components/accounts/accountHomeText";
import { src } from "./sourceText";

const home: AccountHome = {
  supported: true,
  provider: "claude",
  real_home: "/home/me/.claude",
  share_history: false,
  entries: [
    { name: "skills", label: "skills", kind: "link", state: "linked" },
    { name: "agents", label: "agents", kind: "link", state: "own" },
    { name: "commands", label: "commands", kind: "link", state: "pending" },
    { name: "rules", label: "rules", kind: "link", state: "absent" },
    { name: "settings.json", label: "settings", kind: "merge", state: "merged" },
    { name: "CLAUDE.md", label: "CLAUDE.md", kind: "import", state: "imported" },
    { name: "projects", label: "projects", kind: "history", state: "linked" },
  ],
};

describe("homeSummary", () => {
  it("groups entries by what the account does with them, history aside", () => {
    expect(homeSummary(home)).toEqual({
      shared: ["skills", "settings", "CLAUDE.md"],
      pending: ["commands"],
      own: ["agents"],
    });
  });

  it("is empty for a missing status", () => {
    expect(homeSummary(undefined)).toEqual({ shared: [], pending: [], own: [] });
  });
});

describe("copiedLoginWarning", () => {
  it("names the other login and the fix", () => {
    expect(copiedLoginWarning({ supported: true, copied_login_with: ["Personal"] })).toBe(
      "This profile shares a login with Personal; signing in again fixes it."
    );
  });

  it("says nothing when the login is the account's alone", () => {
    expect(copiedLoginWarning({ supported: true, copied_login_with: [] })).toBe("");
  });
});

describe("the Accounts & limits screen", () => {
  const SCREEN = src("components/settings/screens/Accounts.tsx");
  const POOL = src("components/settings/screens/accounts/PoolCard.tsx");
  const BLOCK = src("components/accounts/AccountHome.tsx");

  it("reads who each account is through the connections addon, and the history switch is the pool's", () => {
    expect(SCREEN).toContain('"/api/connections/accounts"');
    expect(SCREEN).toContain('"/api/settings/auth-profiles/pools/" + encodeURIComponent(agent)');
    expect(POOL).toContain("savePool(agent, { share_history: on }");
  });

  it("retires the hidden limit-swap select: the rule is the pool's, inside its card", () => {
    expect(SCREEN).not.toContain("limit_swap");
    expect(POOL).toContain('label="When an account hits its limit"');
    expect(POOL).toContain("savePool(agent, { on_limit: v }");
    expect(Object.keys(LIMIT_SWAP_LABELS)).toEqual(["off", "ask", "auto"]);
  });

  it("promises the login stays the account's own", () => {
    expect(BLOCK).toContain("Its login stays its own.");
    expect(shortHome(home)).toBe("~/.claude");
    expect(shortHome({ supported: true, provider: "codex" })).toBe("~/.codex");
  });
});
