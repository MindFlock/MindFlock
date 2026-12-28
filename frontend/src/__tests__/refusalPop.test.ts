import { describe, expect, it } from "vitest";
import { commandIn } from "../lib/refusalPop";

describe("commandIn", () => {
  it("finds the command a refusal names, whole", () => {
    expect(commandIn("… allow it first: run `mindflock allow-pr o/r#7` in a terminal (add --author …)")).toBe(
      "mindflock allow-pr o/r#7"
    );
  });
  it("offers nothing for any other error, or another program's command", () => {
    expect(commandIn("fatal: `main` is already checked out")).toBe("");
    expect(commandIn("run `rm x`")).toBe("");
    expect(commandIn("")).toBe("");
  });
});
