/** The top box: words that are a command or a setting MindFlock has lead
 * the list, so Enter does them; sending the words to an agent stays one row
 * down (judge 4 daily 7: "switch to light" meant "Send it → New session",
 * and "move billing-export to mac-mini" sent the words to billing-export).
 *
 * Pinned: the commands that lead, the task sentences that must still be
 * sent (more than 25, from real work), the Enter row's words and what it
 * does, and that the row sits above Dispatch in the list. */

import { describe, expect, it } from "vitest";
import { commandFor, commandWords, type CommandCtx } from "../components/omnibox/boxCommands";
import { code } from "./sourceText";

const ctx: CommandCtx = {
  sessions: [
    { name: "billing-export", title: "billing-export" },
    { name: "api-auth", title: "api-auth" },
    { name: "docs", title: "docs-search" },
    { name: "api-docs", title: "api-docs" },
  ],
  computers: [{ device: "mac-mini", host: "mac-mini.local" }, { device: "work-pc" }],
  actions: [{ label: "Go to Routes" }, { label: "New session" }, { label: "Open GitHub", outward: true }],
};

describe("words that are a command lead", () => {
  it.each([
    ["switch to light", { kind: "theme", light: true }],
    ["Switch to dark mode", { kind: "theme", light: false }],
    ["please switch to light", { kind: "theme", light: true }],
    ["change the theme to dark", { kind: "theme", light: false }],
    ["set the app to light mode.", { kind: "theme", light: true }],
    ["turn MindFlock to dark", { kind: "theme", light: false }],
    ["dark mode", { kind: "theme", light: false }],
    ["light theme please", { kind: "theme", light: true }],
    ["go dark", { kind: "theme", light: false }],
    ["move billing-export to mac-mini", { kind: "move", title: "billing-export", name: "billing-export", device: "mac-mini", computer: "mac-mini" }],
    ["Move @api-auth over to the work-pc", { kind: "move", title: "api-auth", name: "api-auth", device: "work-pc", computer: "work-pc" }],
    ["move docs to mac-mini.local", { kind: "move", title: "docs-search", name: "docs", device: "mac-mini", computer: "mac-mini" }],
    ["can you move api-docs to the mac-mini computer", { kind: "move", title: "api-docs", name: "api-docs", device: "mac-mini", computer: "mac-mini" }],
    ["go to routes", { kind: "action", label: "Go to Routes" }],
    ["New session", { kind: "action", label: "New session" }],
  ])("%s", (text, want) => {
    expect(commandFor(text, ctx)).toEqual(want);
  });
});

/** Real task sentences, from the reviews' and the owner's own work: each
 * must still be sent to an agent (no command leads). */
const TASKS = [
  "Fix the footer links on the pricing page",
  "Add rate limiting to the public API",
  "switch the invoice pdf to dark mode",
  "add dark mode to the settings page",
  "make the login page work in dark mode",
  "dark mode for the invoice pdf",
  "the light theme has low contrast on the buttons, fix it",
  "switch the date picker to the light variant",
  "change the default theme to dark for new users",
  "set the chart colours to light grey",
  "move the auth code to a new module",
  "move billing-export's cron to the worker queue",
  "move the csv export to the reports package",
  "move api-auth to the new token store",
  "move billing-export to mac-mini once the tests pass",
  "move billing-export to a new branch",
  "move the docs to the wiki",
  "go to the dashboard and check why the totals are off",
  "go through the failing tests and fix them",
  "open a pull request for the reset tokens",
  "new session handling for the websocket reconnect",
  "turn the light switch component into a toggle",
  "light up the selected row on hover",
  "make the reset tokens last 15 minutes, not 30",
  "can someone look at why the date picker test flakes in safari too",
  "we should add a /health endpoint to acme-api that returns the build version",
  "every friday morning, update the dependencies",
  "the csv export should also handle refunds",
  "rename the light and dark css variables",
  "routes for the admin API need auth",
  "go dark on the marketing site footer",
  "switch to light mode on the landing page",
];

describe("a task sentence is still sent", () => {
  it("has more than 25 of them", () => expect(TASKS.length).toBeGreaterThan(25));
  it.each(TASKS)("%s", (text) => {
    expect(commandFor(text, ctx)).toBeNull();
  });
  it("a bare word is a search, not a switch; several lines never a command", () => {
    expect(commandFor("light", ctx)).toBeNull();
    expect(commandFor("dark", ctx)).toBeNull();
    expect(commandFor("switch to light\nand fix the footer", ctx)).toBeNull();
  });
  it("an outward command never leads by its label", () => {
    expect(commandFor("open github", ctx)).toBeNull();
  });
});

describe("the Enter row", () => {
  it("says what Enter does", () => {
    expect(commandWords({ kind: "theme", light: true }, false)).toEqual({ label: "Switch to light", sub: "Settings › Appearance" });
    expect(commandWords({ kind: "theme", light: true }, true).sub).toBe("It is light already · Settings › Appearance");
    expect(commandWords({ kind: "move", title: "billing-export", name: "billing-export", device: "mac-mini", computer: "mac-mini" }, false)).toEqual({
      label: "Move billing-export to mac-mini",
      sub: "At its next pause, with its branch and changes",
    });
  });

  it("does it: the theme, or the move the Move to menu makes", () => {
    const src = code("components/omnibox/TopBox.tsx");
    expect(src).toMatch(/if \(c\.kind === "theme"\) setTheme\(c\.light\);\s*else if \(c\.kind === "move"\) requestMove\(c\.title, c\.device, c\.computer\);/);
  });

  it("leads the list, above Dispatch (sending stays one row down)", () => {
    const src = code("components/omnibox/TopBox.tsx");
    expect(src).toMatch(/const cmd = !timed && mode === "one" && !guest && !hit && !closedHit && !stopAsk && !unknownAt && !verbAsk \? commandFor\(text,/);
    expect(src).toMatch(/if \(cmd\) lead = commandRow\(cmd, actions, themeLight\);/);
    // "Best match" is pushed before the Dispatch section.
    expect(src.indexOf('out.push({ id: "lead", label: "Best match", rows: [lead] });')).toBeLessThan(src.indexOf('id: "dispatch",\n        label: "Dispatch",\n        rows: [{ key: "dispatch", kind: "dispatch", label: mode === "many"'));
  });
});
