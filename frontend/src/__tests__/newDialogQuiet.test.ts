// Judge 6 newcomer 7: before typing anything, New showed the Enter/@name
// rule, two unlabelled icon buttons and a three-line paragraph about routes.
// The @name half shows once there are two lines or an "@" (screen readers
// always hear it); one session per line shows from the start (judge 8); what a route is shows once, only while the person has none of
// their own; the two buttons carry their words.
import { describe, expect, it } from "vitest";
import { BOX_HINT_LINES, NO_DEFAULT_ROUTE, ROUTE_SAID_KEY, boxHintShown, routeSaysShown, routeWhose } from "../components/dialogs/newSession/startWords";
import { code, css, cssRule } from "./sourceText";

const WIN = code("components/work/NewWorkWindow.tsx");

describe("the Enter/@name rule", () => {
  it("one session per line shows under the empty box from the first moment (judge 8 daily, finding 3)", () => {
    expect(WIN).toContain('<p className="nw-boxhint" id="new-box-hint">');
    expect(WIN).toContain("{platformKeys(BOX_HINT_LINES, onMac())}");
    expect(BOX_HINT_LINES).toBe("Shift+Enter adds a line: each line starts its own session.");
  });
  it("the @name sentence shows with two lines or an @, not for one plain line", () => {
    expect(boxHintShown("")).toBe(false);
    expect(boxHintShown("fix the login bug")).toBe(false);
    expect(boxHintShown("fix the login bug\nadd a test")).toBe(true);
    expect(boxHintShown("@api fix it")).toBe(true);
  });
  it("hidden only visually: the box is still described by it", () => {
    expect(WIN).toContain('aria-describedby="new-box-hint"');
    expect(WIN).toContain('<span className={boxHintShown(p.text) ? undefined : "mf-sr-only"}>{BOX_HINT_NAME}</span>');
    expect(cssRule(css("components/work/newWorkWindow.css"), ".nw-boxfoot")).toContain("justify-content: flex-end");
  });
});

describe("what a route is", () => {
  it("once, and only while the person has no route of their own", () => {
    expect(routeSaysShown({ ownRoute: false, saidBefore: false })).toBe(true);
    expect(routeSaysShown({ ownRoute: false, saidBefore: true })).toBe(false);
    expect(routeSaysShown({ ownRoute: true, saidBefore: false })).toBe(false);
    expect(routeSaysShown({ ownRoute: null, saidBefore: false })).toBe(false);
    expect(ROUTE_SAID_KEY).toBe("mf.new.route-said");
    expect(WIN).toContain("if (routeSays) markRouteSaid();");
  });
  it("after that the Route label's tooltip says it, and a set default is still said", () => {
    expect(WIN).toContain('<b title={routeSays ? undefined : ROUTE_SAYS + (p.routeWhose ? " " + p.routeWhose : "")}>Route</b>');
    expect(WIN).toContain("const whoseShown = p.routeWhose && (routeSays || p.routeWhose !== NO_DEFAULT_ROUTE) ? p.routeWhose : \"\";");
    expect(routeWhose("", [])).toBe(NO_DEFAULT_ROUTE);
    expect(routeWhose("p1", [{ id: "p1", name: "Ship it" }])).toBe("Ship it is your default for new sessions.");
  });
});

describe("the box's two buttons", () => {
  it("carry words, a tooltip and an accessible name holding those words", () => {
    const tools = code("components/work/SavedSetups.tsx");
    expect(tools).toMatch(/id="new-saved-text" aria-label="Insert a saved prompt" title="[^"]+" \{\.\.\.savedMenu\.triggerProps\}>\s*Saved prompts\s*<\/Button>/);
    expect(tools).toMatch(/id="new-shared-files" aria-label="Attach from Shared files" title="[^"]+" \{\.\.\.filesMenu\.triggerProps\}>\s*Shared files\s*<\/Button>/);
  });
});
