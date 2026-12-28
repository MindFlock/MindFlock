/** Wave 1.20 in New: a folder that is not a git project is said plainly
 * before Start (N5), and the folder menu shows the name first with the path
 * under it, shortened in the middle, the full path as a tooltip (D10). */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { code } from "./sourceText";
import { PlainFolderAsk } from "../components/dialogs/newSession/WorkspaceFold";
import { homeOrAbove, shortPath } from "../components/dialogs/newSession";
import { NEW_PURPOSE, NEW_PURPOSE_PLAIN } from "../components/dialogs/newSession/startWords";

const noop = () => {};
const text = (html: string) => html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
const ask = (o: Partial<Parameters<typeof PlainFolderAsk>[0]> = {}) =>
  renderToStaticMarkup(createElement(PlainFolderAsk, { answer: "", top: false, onAnother: noop, onMake: noop, onDirect: noop, onChange: noop, ...o }));

describe("New: a folder that is not a git project (N5)", () => {
  it("says what would happen, then Pick another folder, Make it a project, and quiet Go on anyway", () => {
    const html = ask();
    expect(text(html)).toBe("This folder is not a git project. The agent would change your files directly. Pick another folder Make it a project Go on anyway");
    expect(html).toMatch(/class="btn btn-ghost btn-sm"[^>]*id="new-plain-direct"|id="new-plain-direct"[^>]*class="btn btn-ghost btn-sm"/);
    expect(html).toContain('role="alert"');
  });

  it("never offers to make the home folder (or one above it) a project", () => {
    const t = text(ask({ top: true }));
    expect(t).toContain("This is your whole home folder, and it is not a git project.");
    expect(t).not.toContain("Make it a project");
    expect(homeOrAbove("/Users/me", "/Users/me/")).toBe(true);
    expect(homeOrAbove("/Users", "/Users/me")).toBe(true);
    expect(homeOrAbove("/", "/Users/me")).toBe(true);
    expect(homeOrAbove("~", "/Users/me")).toBe(true);
    expect(homeOrAbove("/Users/me/notes", "/Users/me")).toBe(false);
    expect(homeOrAbove("/Users/mel", "/Users/me")).toBe(false);
  });

  it("answered: one quiet line with Change", () => {
    expect(text(ask({ answer: "make" }))).toBe("It becomes a git project first. The agent works on its own branch; your files stay as they are. Change");
    expect(text(ask({ answer: "direct" }))).toBe("The agent will change the files in this folder directly. Change");
  });

  it("Start waits for the answer, keyed to the folder it was given for; the head drops 'its own branch' while it isn't true", () => {
    const dlg = code("components/dialogs/NewSessionDialog.tsx");
    expect(dlg).toContain('const plainAnswer: "" | "make" | "direct" = !plainFolder ? "" : initRepo ? "make" : plainOk === folderPath ? "direct" : "";');
    expect(dlg).toContain("const plainAsk = plainFolder && !general && !plainAnswer;");
    expect(dlg).toMatch(/: plainAsk\s*\? "This folder is not a git project\. Pick another folder, make it a project, or go on anyway\."/);
    // Page 1 says it under the box; the form says it as Works in.
    expect(dlg).toContain("note={agentMissing ? missingNote : agentSignedOut ? signedOutNote : swapNote || missingRow || plainNote}");
    expect(dlg).toContain("plain={plainAskProps}");
    expect(dlg).toContain("purpose={plainFolder && !general && !initRepo ? NEW_PURPOSE_PLAIN : undefined}");
    expect(NEW_PURPOSE).toContain("its own branch");
    expect(NEW_PURPOSE_PLAIN).not.toContain("branch");
    // No effect resets it as the person types: it is derived (fast typing).
    expect(dlg).not.toMatch(/useEffect\(\(\) => \{[^}]*setPlainOk/);
  });
});

describe("New's folder menu: the name first, the path under it (D10)", () => {
  it("shortens a long path in the middle, keeping where it lives and its name", () => {
    const home = "/Users/me";
    expect(shortPath("/Users/me/code/app", home)).toBe("~/code/app");
    const long = "/private/var/folders/6p/0fzccz716lxcz4m1ybyhbpjm0000gp/T/mfpv-vzh48zg6/repos/acme-web";
    const s = shortPath(long, home);
    expect(s.length).toBe(44);
    expect(s).toContain("\u2026");
    expect(s.startsWith("/private/var/")).toBe(true);
    expect(s.endsWith("/repos/acme-web")).toBe(true);
    expect(shortPath(long.replace("acme-web", "acme-api"), home)).not.toBe(s);
  });

  it("each row: label = the name, sub = the short path, title = the full path", () => {
    const dlg = code("components/dialogs/NewSessionDialog.tsx");
    expect(dlg).toMatch(/label: f\.name \|\| leafName\(f\.path\),\s*sub: shortPath\(f\.path, homePath\),\s*title: f\.path,/);
    const menu = code("components/ui/Menu.tsx");
    expect(menu).toContain("title={item.title}");
  });
});
