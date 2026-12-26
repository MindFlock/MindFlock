/**
 * Settings: one right edge (judge finding 6). A row's last 24 px is its icon
 * slot: the ⋯ "More for this setting" (kit/ScopeChip KeyMenu), or the row's
 * own icon button (Keyboard's +, an agent's ⋯, a voice's ▷). A row with
 * neither keeps the slot empty, so a control ends at the same x with or
 * without one. Measured in the browser on all 20 sections (1161 px on every
 * row at 1440 wide); this pins the rule that does it.
 */
import { describe, expect, it } from "vitest";
import { css, squash } from "./sourceText";

const KIT = squash(css("components/settings/kit/kit.css"));

describe("Settings rows end at one right edge", () => {
  it("a row with no icon of its own keeps the ⋯'s slot, empty", () => {
    const rule = KIT.match(/\.set-page \.ui-row:not\(\.notif-mx-row\) > \.ui-row-ctl:not\(:has\(([^)]*)\)\)::after \{([^}]*)\}/);
    expect(rule).not.toBeNull();
    const [, has, body] = rule!;
    // What fills the slot already: the ⋯, a bare icon button, one in a tooltip.
    expect(has).toContain("> .set-row-more");
    expect(has).toContain("> .btn-icon:last-child");
    expect(has).toContain("> .mf-tip-host:last-child > .btn-icon");
    // The same width as the ⋯ (a small icon button), and never squeezed.
    expect(body).toContain('content: ""');
    expect(body).toContain("flex: none");
    expect(body).toContain("width: var(--button-h-sm)");
  });

  it("the ⋯ is that small icon button", () => {
    // OverflowMenu's trigger: btn-sm btn-icon, var(--button-h-sm) wide.
    expect(squash(css("components/ui/form.css"))).toMatch(/\.btn\.btn-icon\.btn-sm \{ width: var\(--button-h-sm\); \}/);
  });
});
