// Judge 6 newcomer 5: Settings › Projects & git › Per-repo branches drew each
// repo's path heading-size with two underlined links ("Its page › Set"),
// unlike any other row. Now an ordinary card of rows: the repo's name, its
// path small under it, the branch, one Edit button.
import { describe, expect, it } from "vitest";
import { code, css, cssRule } from "./sourceText";

const SRC = code("components/settings/screens/RepoBranches.tsx");

describe("per-repo branches are ordinary settings rows", () => {
  it("a card, and one Row per known repo: name, path as the small line, branch, Edit", () => {
    expect(SRC).toContain('id="workspace-repo-branches"');
    expect(SRC).toContain('title="Per-repo branches"');
    expect(SRC).toContain('<Row key={u.repo} label={repoName(u.repo)} help={u.repo} className="ws-repo-row">');
    expect(SRC).toContain('{u.base.branch || "No base branch"}');
    expect(SRC).toContain('onClick={() => showSettingsPlace("projects/" + u.repo)}');
    expect(SRC).toMatch(/>\s*Edit\s*<\/Button>/);
  });
  it("no heading-size path and no underlined links", () => {
    expect(SRC).not.toContain("Its page ›");
    expect(SRC).not.toContain('className="linklike"');
    expect(SRC).not.toContain("<code>{u.repo}</code>");
    const help = cssRule(css("components/settings/screens/screens.css"), ".ws-repo-row .ui-row-help");
    expect(help).toContain("font-size: var(--fs-sm, 12px)");
    expect(help).toContain("text-overflow: ellipsis");
  });
  it("why the branch is the one, and a passed-over default, stay on hover", () => {
    expect(SRC).toContain('const why = usedLine(u) + (note ? ". " + note : "");');
    expect(SRC).toContain("title={why}");
  });
  it("the override rows and + Add repo are kept", () => {
    expect(SRC).toContain('className="ws-repo-branches"');
    expect(SRC).toContain("+ Add repo");
    expect(SRC).toContain('aria-label={"Remove " + (r.repo || "row")}');
  });
});
