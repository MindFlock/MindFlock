/** A multi-repo ticket source's row can start a ticket in a repo other than
 * the routed one (Options → Repo); Start posts it as `repo`. */

/// <reference types="vite/client" />
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { RepoPick, type ItemRoute } from "../components/intake/kit";
import KIT_RAW from "../components/intake/kit.tsx?raw";
import TICKETS_RAW from "../components/intake/TicketsTab.tsx?raw";

const BACK = "git@github.com:acme/vnext-backend.git";
const FRONT = "git@github.com:acme/vnext-frontend.git";
const CHOICES = [
  { name: "vnext-backend", url: BACK },
  { name: "vnext-frontend", url: FRONT },
];

const html = (route: ItemRoute | null, value = "") =>
  renderToStaticMarkup(
    createElement(RepoPick, { route, value, reference: "sc-1", onChange() {} })
  );

describe("the row's Repo picker", () => {
  it("only appears for a source with several repos", () => {
    expect(html(null)).toBe("");
    expect(html({ repos: ["vnext-backend"], choices: [CHOICES[0]] })).toBe("");
    // An older server sends no choices: nothing to pick from.
    expect(html({ repos: ["vnext-backend"], method: "label" })).toBe("");
  });

  it("defaults to the routed repo and lists every repo of the source", () => {
    const out = html({ repos: ["vnext-frontend"], repo_url: FRONT, method: "label", choices: CHOICES });
    // A ui/Picker, unpicked: it shows (and is named by) the routed default.
    expect(out).toMatch(/<button type="button" class="ui-picker ik-item-repo" aria-haspopup="listbox"/);
    expect(out).toContain('aria-label="Default (vnext-frontend), Repo for sc-1"');
    expect(out).toContain('<span class="ik-item-pick-label">Repo</span>');
    expect(out).toMatch(/class="ui-picker-value">Default \(vnext-frontend\)<\/span>/);
    // Its items: the default first, then every repo of the source.
    expect(KIT_RAW).toContain(
      '{ id: "", label: routed.length ? "Default (" + routed.join(" + ") + ")" : "Default (agent picks)" },\n' +
        "          ...choices.map((c) => ({ id: c.url, label: c.name })),"
    );
  });

  it("says the agent picks when nothing on the ticket routes it yet", () => {
    expect(html({ repos: [], method: "pending", choices: CHOICES })).toContain("Default (agent picks)");
  });

  it("shows a pick as picked", () => {
    const out = html({ repos: ["vnext-frontend"], method: "label", choices: CHOICES }, BACK);
    expect(out).toContain('class="ui-picker ik-item-repo is-picked"');
    expect(out).toMatch(/class="ui-picker-value">vnext-backend<\/span>/);
    expect(out).toContain('aria-label="vnext-backend, Repo for sc-1"');
  });

  it("Start passes the pick, and only when there is one", () => {
    expect(KIT_RAW).toContain("<RepoPick");
    expect(KIT_RAW).toMatch(/effort: effortUsable \? effort : "",\s*repo,/);
    expect(TICKETS_RAW).toContain("onStart={async ({ agent, depth, effort, repo, plan }) => {");
    expect(TICKETS_RAW).toContain("...(repo ? { repo } : {}),");
  });
});
