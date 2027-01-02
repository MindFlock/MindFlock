/** An agent's "done" on a to-do only the person can do is a question, not a
 * tick (day-two audit, k): the server keeps it open with `agent_done`, and the
 * row asks the person to confirm. Source pins: node can't render the
 * extension's own DOM. */

/// <reference types="vite/client" />
import { describe, expect, it } from "vitest";
import EXT_CSS from "../../../backend/web/static/extensions/todo/style.css?raw";
import VIEW_JS from "../../../backend/web/static/extensions/todo/view.js?raw";

describe("a to-do an agent says is done", () => {
  it("shows Confirm on its row while it is open, and Confirm checks it off", () => {
    expect(VIEW_JS).toContain("if (t.agent_done && !t.done) {");
    expect(VIEW_JS).toContain('text: "Agent says done · Confirm"');
    const at = VIEW_JS.indexOf('text: "Agent says done · Confirm"');
    expect(VIEW_JS.slice(VIEW_JS.lastIndexOf("onClick", at), at)).toContain("setDone(t.id, true);");
    expect(EXT_CSS).toContain(".mfx-todo .mfx-todo-chip.is-agent-done {");
  });
});
