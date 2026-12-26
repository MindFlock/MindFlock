/** Needs you's layout, as the approved round-8 picture (21-check-card) and
 * SPEC §5 "One content column" draw it, after the 1.0 owner's-view judge:
 *
 *  - ONE side column, 264 px: the queue takes the session sidebar's place
 *    (body.needs-you-rail), and the sidebar comes back as it was on leaving;
 *    the top bar's sidebar button hides and shows that list here.
 *  - Your list / Your answers once (the lower bar), never also a foot.
 *  - No violet frame round the view after a click or J: a ring only when the
 *    keyboard itself brought focus to the frame (Tab, Esc).
 *  - The stack's peek stays 8 px clear of the "Not now" line.
 *  - The switch says "One at a time · All at once" (SPEC §6.4). */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";
import { code, cssRule, css } from "./sourceText";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});
vi.mock("../api/client", () => {
  const api = vi.fn(async () => ({}));
  return { api, instApi: api, ApiError: class extends Error {} };
});
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));
vi.mock("../lib/errorPop", () => ({ errorPop: vi.fn() }));

const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");
const { useUi } = await import("../state/store");
const { DecisionsView, viewRing } = await import("../components/decisions/DecisionsView");
const { DECK_MODE_WORDS } = await import("../lib/deckMode");
const { sideColumnWords } = await import("../lib/sideColumn");

(globalThis as Record<string, unknown>).document ??= {
  hidden: false,
  title: "MindFlock",
  addEventListener: () => {},
  removeEventListener: () => {},
  getElementById: () => null,
  querySelector: () => null,
  querySelectorAll: () => [],
  dispatchEvent: () => true,
};
(globalThis as Record<string, unknown>).window ??= globalThis;


const nowS = () => Math.floor(Date.now() / 1000);
const asks = (title: string, ago: number) =>
  ({
    title,
    program: "claude",
    provider: "claude",
    status: "running",
    started: true,
    stage: "agent",
    activity: "idle",
    activity_since: nowS(),
    diff_stat: null,
    workspace_missing: false,
    last_turn: null,
    asking: { kind: "question", text: "Go on?", ts: nowS() - ago, dialog_id: null, parsed: false, source: null },
  }) as unknown as Instance;

function render(instances: Instance[]) {
  const c = new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } });
  c.setQueryData(["instances"], instances);
  return renderToStaticMarkup(createElement(QueryClientProvider, { client: c }, createElement(DecisionsView)));
}

beforeEach(() => {
  storage.clear();
  useUi.setState({ deckStart: null, deckReturn: null, deckScope: null, focused: null, narrow: false, sidebarHidden: false } as never);
});

const DC = "components/decisions/Decisions.css";

describe("one side column", () => {
  it("on Needs you the session sidebar is gone and the body is one column; the queue is 264 px", () => {
    expect(cssRule(css(DC), "body.needs-you-rail")).toContain("grid-template-columns: minmax(0, 1fr)");
    expect(cssRule(css(DC), "body.needs-you-rail #sidebar")).toContain("display: none");
    expect(cssRule(css(DC), "body.needs-you-rail .sidebar-resizer")).toContain("display: none");
    expect(cssRule(css(DC), ".dc-split")).toContain("grid-template-columns: 264px minmax(0, 1fr)");
  });

  it("App sets the class only while Needs you shows on a wide window, and never touches the sidebar's own state", () => {
    const app = code("App.tsx");
    expect(app).toMatch(/const needsYouRail = view === "decisions" && !deckOut && !narrowWin;/);
    expect(app).toContain('document.body.classList.toggle("needs-you-rail", needsYouRail)');
    expect(app).not.toMatch(/needsYouRail[\s\S]{0,200}toggleSidebar/);
  });

  it("the queue is drawn in the sidebar's place, and the sidebar button hides and shows it here", () => {
    const cards = [asks("old", 600), asks("young", 60)];
    expect(render(cards)).toContain('id="dc-queue-col"');
    // A server render reads the store's initial state (zustand's server
    // snapshot), so the hidden sidebar is set there for this one render.
    const init = useUi.getInitialState() as { sidebarHidden: boolean };
    init.sidebarHidden = true;
    let hidden = "";
    try {
      hidden = render(cards);
    } finally {
      init.sidebarHidden = false;
    }
    expect(hidden).not.toContain('id="dc-queue-col"');
    expect(hidden).toContain('class="dc-want"');
  });

  it("the sidebar button says what it hides on Needs you", () => {
    expect(sideColumnWords(false)).toEqual({ tip: "Sidebar", show: "Show the sidebar", hide: "Hide the sidebar" });
    expect(sideColumnWords(true).hide).toBe("Hide the list of what waits on you");
    expect(sideColumnWords(true).show).toBe("Show the list of what waits on you");
  });
});

describe("nothing on screen twice", () => {
  it("no Your list / Your answers at the foot of the queue", () => {
    const html = render([asks("old", 600)]);
    expect(html).toContain('id="dc-queue-col"');
    expect(html).not.toContain("dc-queue-foot");
    expect(html).not.toContain('id="dc-yourlist-link"');
    expect(html).not.toContain('id="dc-answers-link"');
  });
});

describe("the view's frame", () => {
  it("rings only when the keyboard brought focus there, never after J, an answer key or a click", () => {
    expect(viewRing("Tab")).toBe(true);
    expect(viewRing("Escape")).toBe(true);
    // Alt+J opens Needs you: the keyboard brought focus here (SPEC §15.1).
    expect(viewRing({ key: "j", altKey: true })).toBe(true);
    expect(viewRing({ key: "j", altKey: false })).toBe(false);
    for (const k of ["j", "J", "y", "n", "Enter", "ArrowDown", "pointer", ""]) expect(viewRing(k), k).toBe(false);
    expect(cssRule(css(DC), "#decisions-view:focus-visible:not([data-ring])")).toContain("outline: none");
  });
});

describe("the stack's peek", () => {
  it("is scaled from the card's foot, at most --dc-peek, and the Not now line keeps 8 px clear of it", () => {
    const sheet = css(DC);
    expect(cssRule(sheet, ".dc-ghost-1")).toContain("transform-origin: 50% 100%");
    expect(cssRule(sheet, ".dc-ghost-2")).toMatch(/translateY\(calc\(var\(--dc-peek\) - var\(--dc-peek\) \/ 2 \* var\(--dc-pull\)\)\)/);
    expect(cssRule(sheet, ".dc-under")).toContain("margin-top: calc(var(--dc-peek, 10px) + 8px)");
    // Scaled in width only: a tall card's edges peek out no further.
    expect(cssRule(sheet, ".dc-ghost-1")).toMatch(/scale\(calc\([^;]*\), 1\)/);
  });
});

describe("the switch", () => {
  it("says One at a time · All at once (SPEC §6.4)", () => {
    expect([DECK_MODE_WORDS.cards.label, DECK_MODE_WORDS.list.label]).toEqual(["One at a time", "All at once"]);
  });
});
