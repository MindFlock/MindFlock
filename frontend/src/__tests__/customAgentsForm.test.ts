/** Settings → Custom agents: adding one that won't start as typed (a shell
 * alias) must leave a way to fix it, and the form must say what each field
 * does before you save — found walking the screen as a new user (polish
 * pass 3, area c). */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { CustomAgentForm, Providers, editingAfterSave, sourceBadge } from "../components/settings/screens/Providers";
import src from "../components/settings/screens/Providers.tsx?raw";

const EMPTY = { name: "", program: "", binary: "", args: "", resume: "", skip: "" };

/** The form (it opens from "Add a custom agent…", so it renders alone). */
const html = (tomlDir = "") =>
  renderToStaticMarkup(
    createElement(CustomAgentForm, {
      form: EMPTY,
      editing: null,
      tomlDir,
      error: "",
      warning: "",
      onChange: () => {},
      onSave: () => {},
      onCancel: () => {},
    })
  );

/** The whole screen, before anything was read. */
const screen = () =>
  renderToStaticMarkup(createElement(Providers, { active: true, gotoScreen: () => {}, onOpenSysLogsPane: () => {} }));

describe("saving a custom agent that answers with a launch warning", () => {
  it("switches the form to editing that agent, so the fix is a PUT, not a second Add", () => {
    // The server saved it AND warned it won't start (alias, bad path). On the
    // Add form the next click POSTed the same name: 409 "already exists".
    expect(editingAfterSave("claudekiro", "'claudekiro' was not found on PATH.")).toBe("claudekiro");
  });

  it("closes the form after a clean save", () => {
    expect(editingAfterSave("mycli", "")).toBeNull();
  });
});

describe("the add form", () => {
  it("labels every field (placeholders vanished as you typed)", () => {
    const out = html();
    for (const [id, label] of [
      ["prov-new-name", "Name"],
      ["prov-new-binary", "Program path"],
      ["prov-new-args", "Launch flags"],
      ["prov-new-resume", "Resume flag"],
      ["prov-new-skip", "Skip-permissions flag"],
      ["prov-new-program", "Also matches"],
    ]) {
      // One ui/Row per field: its label, then the field with that id, inside the same row.
      const re = new RegExp(`<span id="[^"]*" class="ui-row-label">${label}(?:(?!data-ui-row).)*id="${id}"`);
      expect(out, id).toMatch(re);
    }
  });

  it("explains the shell-alias trap at the binary path field, before saving", () => {
    const out = html();
    // The row's help and its tip, before the field.
    const binary = out.slice(out.indexOf('id="prov-row-binary"'), out.indexOf('id="prov-new-binary"'));
    expect(binary).toContain("shell alias");
    expect(binary).toContain("plain shell");
  });

  it("says the 'also matches' names don't change what runs", () => {
    const out = html();
    const program = out.slice(out.indexOf('id="prov-row-program"'), out.indexOf('id="prov-new-program"'));
    expect(program).toContain("doesn&#x27;t change what runs");
  });

  it("points at the TOML file for what the form doesn't cover", () => {
    expect(html()).toContain('id="prov-toml-hint"');
    expect(html()).toContain("~/.mindflock-assistant/providers/");
  });

  it("names the folder the server actually reads (providers_dir), the default only until it answers", () => {
    expect(src).toContain("s.value?.providers_dir");
    expect(src).toContain('(tomlDir || "~/.mindflock-assistant/providers/")');
    expect(html("~/elsewhere/providers")).toContain("~/elsewhere/providers");
    expect(html("~/elsewhere/providers")).not.toContain("~/.mindflock-assistant/providers/");
  });

  it("opens from one button at the foot of the list (SPEC §9.3: Add a custom agent…)", () => {
    const out = screen();
    expect(out).toContain('id="prov-list"');
    expect(out).toContain("Add a custom agent…");
    // Closed until asked for: the agents you have read first.
    expect(out).not.toContain('id="prov-add"');
    expect(src).toContain("{formOpen || editing ? (");
  });
});

describe("a provider's source badge", () => {
  it("reads as words, not the registry's code", () => {
    expect(sourceBadge("builtin")).toBe("built in");
    expect(sourceBadge("user")).toBe("custom");
  });
});
