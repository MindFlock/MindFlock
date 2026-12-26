// "Set it up myself" reads in the order a person thinks (workspace sweep,
// pass 2): what (the task), where (place, folder, works in), who (the agent
// beside the folder), then the extras under More options — the model and
// the templates strip with its note. "Runs on" stays above it all.
// Simulated preference vs the old order: non-programmers 9–0, programmers
// 4–2, switchers 1–0.
import { describe, expect, it } from "vitest";
import DIALOG from "../components/dialogs/NewSessionDialog.tsx?raw";

const form = DIALOG.slice(DIALOG.indexOf("{page === 1 ? ("));
const page2 = form.slice(form.indexOf(") : ("));
const at = (s: string) => page2.indexOf(s);

describe("the New form's order", () => {
  it("task first, then where, then works in, then More options", () => {
    const order = ["<TaskField", "<WhereRow", "<FolderField", "<AgentFields", "<WorksIn", 'id="new-advanced"'];
    const idx = order.map(at);
    expect(idx.every((i) => i >= 0)).toBe(true);
    expect([...idx].sort((a, b) => a - b)).toEqual(idx);
  });
  it("the model and the templates live under More options", () => {
    const more = page2.slice(at('id="new-advanced"'));
    expect(more).toContain("<ModelRow");
    expect(more).toContain("<TemplatesStrip");
    expect(more).toContain('id="new-templates-hint"');
    expect(page2.slice(0, at('id="new-advanced"'))).not.toContain("<ModelRow");
  });
  it("the fold is named for what it holds (never a second More options), its summary only what is not the default", () => {
    expect(DIALOG).toContain('export const FOLD_WORDS = "Name, model, templates and more";');
    expect(DIALOG).toContain("const moreSummary = moreBits.join(\" · \");");
    expect(DIALOG).not.toContain('"model, name, route, templates"');
    expect(DIALOG).toContain('if (profileModel) moreBits.unshift("model " + profileModel);');
  });
  it("Runs on stays above the form", () => {
    expect(DIALOG.indexOf("{page === 1 ? (")).toBeGreaterThan(DIALOG.indexOf("(this device)"));
  });
});
