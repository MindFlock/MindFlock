/** A start sent to another computer that never said whether it started it
 * (components/sidebar/UnsettledStarts.tsx, GET /api/placement/unsettled):
 * a row of two calm lines, and a card with Start it here and what happens
 * if both computers started it. Words say "computer", never "device". */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

const api = vi.fn(() => new Promise(() => {}));
vi.mock("../api/client", () => ({
  api: (...a: unknown[]) => api(...(a as [])),
}));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const store: Record<string, string> = {};
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (k in store ? store[k] : null),
  setItem: (k: string, v: string) => {
    store[k] = String(v);
  },
  removeItem: (k: string) => {
    delete store[k];
  },
});
const g = globalThis as Record<string, unknown>;
g.window ??= {
  isSecureContext: true,
  location: { hash: "" },
  addEventListener: () => {},
  removeEventListener: () => {},
};
g.document ??= {
  documentElement: {
    getAttribute: () => null,
    classList: { contains: () => false },
  },
  getElementById: () => null,
  addEventListener: () => {},
  removeEventListener: () => {},
};

const { UnsettledRow, bothLine, waitingLine, startName, computerName } = await import("../components/sidebar/UnsettledStarts");

const waiting = {
  id: "place-1a2b",
  device: "mac-mini-7f3a",
  label: "mac-mini",
  title: "mac-mini-7f3a::fix-login",
  name: "fix-login",
  task: "Fix the login redirect loop",
  since: 1,
  state: "unknown",
  sentence: "Waiting to hear from mac-mini whether it started this",
  actions: ["here"],
};

describe("the row", () => {
  const html = renderToStaticMarkup(createElement(UnsettledRow, { start: waiting }));

  it("is two lines: its name and the server's sentence", () => {
    expect(html).toContain('<li class="inst unsettled-start" data-unsettled="place-1a2b"');
    expect(html).toContain('<span class="title">fix-login</span>');
    expect(html).toContain('<span class="lineage unsettled-line">Waiting to hear from mac-mini whether it started this</span>');
    // Not a session: nothing selects, moves or opens it by title.
    expect(html).not.toContain("data-title=");
  });

  it("its card has Start it here and says what happens if both started it", () => {
    const cardHtml = html.split('class="row-card"')[1];
    expect(cardHtml).toMatch(/<button type="button" class="btn[^"]*unsettled-here"[^>]*>Start it here<\/button>/);
    expect(cardHtml).toContain("Fix the login redirect loop");
    expect(cardHtml).toContain("If mac-mini had already started it, it runs on both computers: close the one you don&#x27;t need.");
  });

  it("never says device", () => {
    // The words on screen (attributes aside: the id names it).
    expect(html.replace(/<[^>]*>/g, " ")).not.toMatch(/device/i);
    expect(bothLine(waiting) + waitingLine(waiting)).not.toMatch(/device/i);
    expect(computerName({ label: "", device: "" })).toBe("the other computer");
  });
});

describe("the words", () => {
  it("fall back when the server sent no sentence or name", () => {
    expect(waitingLine({ ...waiting, sentence: "" })).toBe("Waiting to hear from mac-mini whether it started this");
    expect(startName({ ...waiting, name: "" })).toBe("Fix the login redirect loop");
  });

  it("a start that failed here has no one to wait for: Start it here tries again", () => {
    const failed = {
      ...waiting,
      state: "here",
      sentence: "Not started yet: MindFlock restarted while starting it here",
    };
    expect(bothLine(failed)).toBe("Start it here tries it on this computer again.");
  });

  it("no Start it here when the server offers none", () => {
    const html = renderToStaticMarkup(createElement(UnsettledRow, { start: { ...waiting, actions: [] } }));
    expect(html).not.toContain("Start it here");
  });
});
