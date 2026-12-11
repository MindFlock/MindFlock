import { describe, expect, it } from "vitest";
import {
  REASON_LABEL,
  fixableNote,
  isPendingTry,
  newestNewer,
  reasonSummary,
  triesLabel,
  tryAgainText,
} from "../lib/couldntDo";
import { modelLabel } from "../components/todo/CouldntDoView";

/** The app's sources by path under src/ (Vite's glob: no node types here). */
const SOURCES: Record<string, string> = Object.fromEntries(
  Object.entries(
    import.meta.glob<string>(["../**/*.{ts,tsx}", "!../__tests__/**"], { query: "?raw", import: "default", eager: true })
  ).map(([path, text]) => [path.replace(/^\.\.\//, ""), text])
);
const read = (rel: string): string => {
  const text = SOURCES[rel];
  if (text === undefined) throw new Error("no such source: " + rel);
  return text;
};

describe("the reason summary over the list", () => {
  it("counts each reason, leaving out the zeros", () => {
    expect(reasonSummary({ unclear: 5, no_check: 3, model_limit: 1, unsorted: 0 })).toBe(
      "5 unclear · 3 no way to check · 1 model can't yet"
    );
    expect(reasonSummary({ unclear: 0, no_check: 0, model_limit: 0, unsorted: 2 })).toBe("2 not sorted");
    expect(reasonSummary({ unclear: 0, no_check: 0, model_limit: 0, unsorted: 0 })).toBe("");
    expect(reasonSummary(null)).toBe("");
  });

  it("says how many of the sorted ones are fixable now", () => {
    expect(fixableNote({ unclear: 5, no_check: 3, model_limit: 1, unsorted: 4 })).toBe(
      "8 of 9 sorted can be fixed now: a clearer request or a way to check it."
    );
    expect(fixableNote({ unclear: 1, no_check: 0, model_limit: 0, unsorted: 0 })).toMatch(/^Every sorted one/);
    expect(fixableNote({ unclear: 0, no_check: 0, model_limit: 2, unsorted: 0 })).toBe("");
    expect(fixableNote({ unclear: 0, no_check: 0, model_limit: 0, unsorted: 3 })).toBe("");
  });

  it("labels every reason in plain words", () => {
    expect(REASON_LABEL).toEqual({
      unclear: "Unclear request",
      no_check: "No way to check it",
      model_limit: "Model can't yet",
      "": "Not sorted",
    });
  });
});

describe("Try again's prefill", () => {
  const item = { task: "Make the importer handle CSV", what_went_wrong: "It never ran the tests", reason: "" as const };

  it("carries the task, what went wrong, and the ask to say how it will be checked", () => {
    const t = tryAgainText(item);
    expect(t.startsWith("Make the importer handle CSV\n\n")).toBe(true);
    expect(t).toContain("What went wrong:\nIt never ran the tests");
    expect(t).toContain("say how the result will be checked");
    expect(t).toContain("If you still can't do it, say so plainly");
  });

  it("adds a line for the reason it was sorted under", () => {
    expect(tryAgainText({ ...item, reason: "unclear" })).toContain("ask before you start");
    expect(tryAgainText({ ...item, reason: "no_check" })).toContain("Set one up before you change anything");
    expect(tryAgainText({ ...item, reason: "model_limit" })).not.toContain("Last time the request");
  });

  it("leaves out what went wrong when nothing was said", () => {
    expect(tryAgainText({ ...item, what_went_wrong: "  " })).not.toContain("What went wrong");
  });

  it("names the newest newer model, or nothing", () => {
    expect(newestNewer({ newer_models: ["opus-5", "opus-4.9"] })).toBe("opus-5");
    expect(newestNewer({ newer_models: [] })).toBe("");
    expect(newestNewer({})).toBe("");
  });

  it("records the try only for the create it opened", () => {
    const now = 1_000_000;
    const p = { id: "cd_1", head: "make the importer handle csv", at: now };
    expect(isPendingTry(p, tryAgainText(item), now + 1000)).toBe(true);
    // Retyped from scratch, or something else entirely: not this try.
    expect(isPendingTry(p, "Fix the login page", now + 1000)).toBe(false);
    // Left open for hours: the next create is somebody else's.
    expect(isPendingTry(p, tryAgainText(item), now + 3 * 3600 * 1000)).toBe(false);
    expect(isPendingTry(null, tryAgainText(item), now)).toBe(false);
  });
});

describe("rows", () => {
  it("say how many tries and how the last one went", () => {
    expect(triesLabel([])).toBe("");
    expect(triesLabel([{ ts: 1, session: "a", model: "", outcome: "started" }])).toBe("1 try · last one started");
    expect(
      triesLabel([
        { ts: 1, session: "a", model: "", outcome: "failed" },
        { ts: 2, session: "b", model: "", outcome: "done" },
      ])
    ).toBe("2 tries · last one reported done");
  });

  it("name the model, or the agent's default", () => {
    expect(modelLabel({ model: "opus", program: "claude" })).toBe("opus");
    expect(modelLabel({ model: "", program: "claude" })).toBe("claude · default model");
    expect(modelLabel({ model: "", program: "" })).toBe("");
  });
});

describe("wiring", () => {
  it("the session menu offers Couldn't do this… and opens its dialog", () => {
    const table = read("lib/sessionActionTable.ts");
    expect(table).toContain('label: "Couldn’t do this…"');
    expect(table).toContain('openDialogFor("couldnt-do", t)');
    expect(read("lib/sessionMenu.ts")).toContain('fromTable("couldntDo"');
    expect(read("App.tsx")).toContain("<CouldntDoDialog />");
  });

  it("the dialog never uses window.prompt/alert/confirm", () => {
    for (const f of ["components/dialogs/CouldntDoDialog.tsx", "components/todo/CouldntDoView.tsx", "lib/couldntDo.ts"]) {
      expect(read(f)).not.toMatch(/window\.(prompt|alert|confirm)\(/);
    }
  });

  it("a create records the pending try", () => {
    expect(read("lib/newSessionSubmit.ts")).toContain("claimTry(inst.title, body)");
  });

  it("copy never says impossible", () => {
    for (const f of ["components/dialogs/CouldntDoDialog.tsx", "components/todo/CouldntDoView.tsx", "lib/couldntDo.ts"]) {
      expect(read(f).toLowerCase()).not.toContain("impossible");
    }
  });
});
