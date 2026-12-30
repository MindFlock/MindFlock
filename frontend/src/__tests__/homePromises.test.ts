/** Promises New's window kept, kept by Home (PR 623's journeys): New's Tab
 * stays inside and Escape gives focus back; "@name" in New session sends
 * nothing until every name matches a session; several lines offer one
 * session with all of them. The journeys walk them in a browser
 * (tests/e2e/a11y/test_keyboard_walks.py, round8/test_r8_1_rules.py). */

import { describe, expect, it } from "vitest";
import { addressedAll, namesAnd, unknownName } from "../components/dialogs/newSession/startWords";
import { code } from "./sourceText";

describe("Home open large keeps the keyboard like a dialog", () => {
  const src = code("components/home/HomeOverView.tsx");
  it("Tab wraps inside it, never into the covered grid; a portal menu keeps its own Tab", () => {
    expect(src).toContain('else if (e.key === "Tab" && box.current && box.current.contains(e.target as Node)) trapTab(e, box.current);');
  });
  it("closing gives the focus back to what opened it, unless a click took it elsewhere", () => {
    expect(src).toContain("opener.current = typeof document === \"undefined\" ? null : (document.activeElement as HTMLElement | null);");
    expect(src).toContain("if (now && now !== document.body && !(el && el.contains(now))) return;");
    expect(src).toContain("focusBackTarget(opener.current, behind.current)?.focus({ preventScroll: true });");
    // Not a modal: nothing makes the sidebar inert.
    expect(src).not.toContain("holdInert");
    expect(src).not.toContain("useModalFocus");
  });
});

describe("@name in New session", () => {
  const live = ["api-auth", "worker-ui", "mac-mini::ios-push", "ios-push"];
  it("a name that matches no session is said, and nothing is sent to any name", () => {
    expect(unknownName("@no-such-name do it", live)).toBe("No session is called @no-such-name. Nothing will be sent until the name matches.");
    expect(unknownName("@api-auth @worker-uix go", live)).toContain("until every name matches");
    expect(addressedAll(null, "@api-auth @worker-ui go", live)).toEqual(["api-auth", "worker-ui"]);
    expect(namesAnd(["api-auth", "worker-ui"])).toBe("api-auth and worker-ui");
    // Another computer's session answers to its bare name too.
    expect(unknownName("@ios-push go", live)).toBe("");
  });
  it("the field says it and its Send is off; Enter does nothing", () => {
    const f = code("components/home/HomeField.tsx");
    expect(f).toContain('const ordered = mode === "new" && text.trim().startsWith("@");');
    expect(f).toContain("const badName = ordered && rows ? unknownName(text.trim(), live) : \"\";");
    expect(f).toContain("if (!t || badName) return;");
    expect(f).toContain("disabled={!text.trim() || !!badName}");
    expect(f).toContain('{badName || (goesTo.length ? "Goes to " + namesAnd(goesTo) : "Enter sends · Shift+Enter for a new line")}');
    expect(f).toContain('goesTo.length > 1 ? "Send to " + goesTo.length + " sessions"');
  });
});

describe("several lines in New session", () => {
  const s = code("components/home/NewStart.tsx");
  it("offer one session with all of them, and back", () => {
    expect(s).toContain('const several = !!lines && lines.length > 1 && lines.every((it) => it.action === "new");');
    expect(s).toContain("const items = lines && several && together ? [{ ...lines[0], line: text.trim() }] : lines;");
    expect(s).toContain('{together ? lines.length + " sessions, one per line" : "One session with all " + lines.length + " lines"}');
    // A change on the one card is the first line's, so it stays when split again.
    expect(s).toContain("change={(c) => plan.change(together && lines ? lines[0].line : it.line, c)}");
  });
});
