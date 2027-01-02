/** L5: which build is running, readable off any window — Settings › Updates
 * says the short commit after the version, the bottom bar's computer button
 * says the build in its hover (GET /api/version {version, commit}). */

import { describe, expect, it } from "vitest";
import { buildWords, shortCommit } from "../lib/build";
import ADVANCED from "../components/settings/screens/Advanced.tsx?raw";
import COMPUTER from "../components/bars/items/computer/ComputerItem.tsx?raw";

const SHA = "0123456789abcdef0123456789abcdef01234567";

describe("which build is running", () => {
  it("quotes a commit by its first 7 characters, nothing for no commit", () => {
    expect(shortCommit(SHA)).toBe("0123456");
    expect(shortCommit("ABCDEF0123")).toBe("abcdef0");
    expect(shortCommit("")).toBe("");
    expect(shortCommit(null)).toBe("");
    expect(shortCommit("not a sha")).toBe("");
  });

  it("says the version and the build, whatever of them is known", () => {
    expect(buildWords({ version: "1.36.0", commit: SHA })).toBe("MindFlock 1.36.0, build 0123456");
    expect(buildWords({ version: "1.36.0", commit: "" })).toBe("MindFlock 1.36.0");
    expect(buildWords({ commit: SHA })).toBe("MindFlock, build 0123456");
    expect(buildWords({})).toBe("");
    expect(buildWords(null)).toBe("");
  });

  it("Settings › Updates says the build after the version, the full commit in its hover", () => {
    const line = ADVANCED.slice(ADVANCED.indexOf('<span id="upd-version">'));
    const at = line.indexOf("This is {current}");
    expect(at).toBeGreaterThan(0);
    expect(line.slice(at, at + 200)).toContain(", build <span title={info?.commit}>{shortCommit(info?.commit)}</span>");
  });

  it("the bottom bar's computer button says the build in its hover, not in its name", () => {
    expect(COMPUTER).toContain("const build = buildWords(useBuild());");
    expect(COMPUTER).toContain('label={build ? view.title + " · " + build : view.title}');
    expect(COMPUTER).toContain("ariaLabel={view.title}");
  });
});
