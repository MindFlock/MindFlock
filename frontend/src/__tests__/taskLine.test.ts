/** The rail row's task line (components/sidebar/TaskLine): the server's task
 * headline under the session name, the full prompt on hover.
 *
 * Pinned: the headline wins over the raw prompt; an older server (no
 * headline) falls back to the prompt's first line, then the create task's;
 * the tooltip is always the whole prompt that was typed; nothing at all
 * renders no span; and the row really draws it through TaskLine. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { MODEL_PURPOSE_NOTE, TaskLine, taskLineOf } from "../components/sidebar/TaskLine";
import { normCode } from "./sourceText";

const FULL = "ok so can you please fix the bug where the pin bar draws below the terminal\nit started after the refactor";

describe("taskLineOf", () => {
  it("shows the headline and hovers the whole prompt", () => {
    const line = taskLineOf({
      task_headline: "Fix pin bar drawing below terminal",
      last_prompt: "ok so can you please fix the bug where the pin bar draws below the terminal",
      last_prompt_full: FULL,
      task: "build the sidebar",
    });
    expect(line.text).toBe("Fix pin bar drawing below terminal");
    expect(line.title).toBe(FULL);
  });

  it("falls back to the prompt, then the create task, on an older server", () => {
    expect(taskLineOf({ last_prompt: "rename the flag", task: "x" }).text).toBe("rename the flag");
    expect(taskLineOf({ task: "\n  add a README section\nwith details" }).text).toBe("add a README section");
    expect(taskLineOf({ task: "\n  add a README section\nwith details" }).title).toBe(
      "add a README section\nwith details",
    );
  });

  it("hovers the prompt the headline came from, not a later 'continue'", () => {
    // The server kept the last real task AND the prompt behind it.
    const line = taskLineOf({
      task_headline: "Add dark mode toggle",
      task_headline_prompt: "please add a dark mode toggle to settings",
      last_prompt: "continue",
      last_prompt_full: "continue",
    });
    expect(line.text).toBe("Add dark mode toggle");
    expect(line.title).toBe("please add a dark mode toggle to settings");
  });

  it("falls back to the newest prompt for the hover on an older server", () => {
    const line = taskLineOf({ task_headline: "Add dark mode toggle", last_prompt_full: "continue" });
    expect(line.title).toBe("continue");
  });

  it("shows the purpose first; a model's summary says so in its tooltip", () => {
    const line = taskLineOf({
      purpose: "Lets people reset a forgotten password by email",
      purpose_source: "model",
      task_headline: "Add reset flow",
      task_headline_prompt: "add a password reset flow to the auth api",
    });
    expect(line.text).toBe("Lets people reset a forgotten password by email");
    expect(line.title).toBe(MODEL_PURPOSE_NOTE + "\n\nadd a password reset flow to the auth api");
    expect(MODEL_PURPOSE_NOTE).toBe("Summary written by a model from your prompts");
  });

  it("a purpose that is the prompt itself: its first line, the whole prompt on hover", () => {
    const line = taskLineOf({ purpose: "fix the flaky dashboard test\nit races the clock", purpose_source: "prompt", task_headline: "x" });
    expect(line.text).toBe("fix the flaky dashboard test");
    expect(line.title).toBe("fix the flaky dashboard test\nit races the clock");
  });

  it("an empty purpose falls back to the headline", () => {
    expect(taskLineOf({ purpose: "  ", purpose_source: "model", task_headline: "Add dark mode" }).text).toBe("Add dark mode");
    expect(taskLineOf({ purpose: null, task_headline: "Add dark mode" }).text).toBe("Add dark mode");
  });

  it("is empty when there is nothing to say", () => {
    expect(taskLineOf({}).text).toBe("");
    expect(taskLineOf({ task_headline: null, last_prompt: null, task: null }).text).toBe("");
    expect(taskLineOf({ task_headline: "  " }).text).toBe("");
  });
});

describe("TaskLine", () => {
  const html = (inst: Parameters<typeof taskLineOf>[0]) => renderToStaticMarkup(createElement(TaskLine, { inst }));

  it("renders the headline in the task-line slot with its prompt as the title", () => {
    const out = html({
      task_headline: "Investigate server memory use",
      task_headline_prompt: "why is the server using so much memory",
      last_prompt_full: "yes",
    });
    expect(out).toBe(
      '<span class="lineage task-line" title="why is the server using so much memory">Investigate server memory use</span>',
    );
  });

  it("escapes what the user typed", () => {
    const out = html({ task_headline: "Fix <b> tags", last_prompt_full: 'fix the "<b>" tags' });
    expect(out).toContain("Fix &lt;b&gt; tags");
    expect(out).toContain('title="fix the &quot;&lt;b&gt;&quot; tags"');
  });

  it("renders nothing without a task", () => {
    expect(html({})).toBe("");
  });

  it("is what the rail row draws", () => {
    const row = normCode("components/sidebar/SidebarRow.tsx");
    expect(row).toContain("<TaskLine inst={inst} name={shown} />");
    // The old inline span (prompt text, no headline) is gone.
    expect(row).not.toContain("title={String(inst.last_prompt_full");
  });
});

// Judge 6 newcomer 2: the second line never says the name again in other words.
import { sameAsName, taskLineUnder } from "../components/sidebar/TaskLine";

describe("the second line under the name", () => {
  const name = "make-small-web-page-keeps-to-do";
  it("a headline that only restates the name is the name again", () => {
    expect(sameAsName("Make small web page", name)).toBe(true);
    expect(sameAsName("Make the small web pages", name)).toBe(true);
    expect(sameAsName("Fix the login redirect", name)).toBe(false);
    expect(sameAsName("", name)).toBe(false);
  });
  it("then the task as written shows, when it says more", () => {
    const inst = { task_headline: "Make small web page", task_headline_prompt: "Make a small web page that keeps a to-do list" };
    expect(taskLineUnder(inst, name).text).toBe("Make a small web page that keeps a to-do list");
  });
  it("and nothing when the task says no more than the name", () => {
    expect(taskLineUnder({ task_headline: "Fix typo", task: "Fix the typo in the README" }, "fix-typo-readme").text).toBe("");
  });
  it("a line that says something else is left as it is", () => {
    const inst = { purpose: "Adds refunds to the CSV export", purpose_source: "model" as const };
    expect(taskLineUnder(inst, "csv-export").text).toBe("Adds refunds to the CSV export");
  });
});
