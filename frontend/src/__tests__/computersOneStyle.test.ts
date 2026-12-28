/** Judge 5 daily 10: Settings › Your computers changed style halfway down:
 * an upper-case "ADVANCED — OTHER WAYS TO TRUST A MACHINE" fold and a "YOU"
 * heading over plain full-width inputs, under cards of grouped rows. Both
 * are now the page's ui/Card with ui/Rows, down to the last row. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

vi.mock("../api/client", () => ({ api: vi.fn(() => new Promise(() => {})) }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));
vi.mock("../lib/clipboard", () => ({ copyText: vi.fn(async () => true) }));

const { PersonCardView, draftOf } = await import("../components/settings/screens/PersonCard");

const person = { id: "00000000-0000-4000-8000-00000000000a", name: "Ada", git_name: "Ada L", git_email: "ada@example.com" };

describe("the You card", () => {
  const html = renderToStaticMarkup(createElement(PersonCardView, { person, draft: draftOf(person) }));

  it("is a card of rows: its title, then Name, Git author name and email, Person id, each a row", () => {
    expect(html).toContain('class="ui-card');
    expect(html).not.toContain("set-section-title");
    expect(html).not.toContain('class="set-row');
    const rows = [...html.matchAll(/<span id="[^"]+-label" class="ui-row-label">([^<]+)<\/span>/g)].map((m) => m[1]);
    expect(rows).toEqual(["Name", "Git author name", "Git author email", "Person id"]);
    // The inputs are the page's fields, not bare full-width ones.
    expect(html.match(/class="ui-field-input"/g)?.length).toBe(3);
    expect(html).not.toMatch(/<input type="text"/);
  });

  it("Save sits at the card's head as its one action", () => {
    expect(html).toMatch(/id="person-save" disabled=""/);
  });

  it("its loading line is the same card", () => {
    const loading = renderToStaticMarkup(createElement(PersonCardView, { person: null, draft: draftOf(null) }));
    expect(loading).toContain('class="ui-card');
    expect(loading).toContain("Loading…");
  });
});

describe("Other ways to trust a computer", () => {
  const src = code("components/settings/screens/DevicesAdvanced.tsx");

  it("is a card with its rows in More options, not an upper-case <details> fold", () => {
    expect(src).not.toContain("<details");
    expect(src).not.toContain("<summary");
    expect(src).not.toContain("set-section-title");
    expect(src).not.toContain('className="set-row"');
    expect(src).toMatch(/<Card\s+id="devices-advanced"[\s\S]*?title="Other ways to trust a computer"[\s\S]*?more=\{\{/);
  });

  it("each way is a row; the token input is the page's field", () => {
    for (const label of ['label="Allow remote control"', 'label="Pair by pasted token"', 'label="Trusted Tailscale accounts"']) expect(src).toContain(label);
    expect(src).toMatch(/<Field\s+type="password"\s+id="device-token-input"/);
    expect(src).not.toMatch(/<input\b/);
  });
});
