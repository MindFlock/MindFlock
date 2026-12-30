/** Home's header never says "Ready" while its agent sits at a screen of its
 * own (a sign-in, a first-run menu): the server reads its input box
 * (core/home_agent.input_box) and says so; beside it, Open Home's agent, on
 * the computer it runs on. */

import { describe, expect, it, vi } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

vi.mock("../api/client", () => ({ api: vi.fn(), ApiError: class extends Error {} }));

const { AgentLine } = await import("../components/home/HomePane");
type HomeAgent = import("../components/home/homeApi").HomeAgent;

const SCREEN = "At a screen of its own (a sign-in or a question)";
// As the markup writes it (the apostrophe escaped).
const SCREEN_HTML = SCREEN.replace("'", "&#x27;");
const draw = (agent: HomeAgent, here: boolean) => renderToStaticMarkup(createElement(AgentLine, { agent, here }));

describe("Home's agent in Home's header", () => {
  it("says Ready only when it is at its prompt", () => {
    const html = draw({ state: "idle", line: "Ready", enabled: true, screen: false }, true);
    expect(html).toContain(">Ready<");
    expect(html).not.toContain("Open Home's agent");
    expect(html).not.toContain("is-waiting");
  });

  it("at a screen of its own: says so, with Open Home's agent beside it", () => {
    const html = draw({ state: "asks", line: SCREEN, enabled: true, screen: true }, true);
    expect(html).toContain(SCREEN_HTML);
    expect(html).not.toContain(">Ready<");
    expect(html).toContain(">Open Home&#x27;s agent<");
    expect(html).toContain('role="status"');
    // The line first, the button after it.
    expect(html.indexOf("At a screen")).toBeLessThan(html.indexOf("Open Home"));
  });

  it("a question in its terminal also offers Open Home's agent", () => {
    const html = draw({ state: "asks", line: "Asks you something in its terminal", enabled: true }, true);
    expect(html).toContain("Open Home&#x27;s agent");
  });

  it("on another computer, the words but no button (its terminal is not here)", () => {
    const html = draw({ state: "asks", line: SCREEN, enabled: true, screen: true }, false);
    expect(html).toContain(SCREEN_HTML);
    expect(html).not.toContain("Open Home");
  });
});
