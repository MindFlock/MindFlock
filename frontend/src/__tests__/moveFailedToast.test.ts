/**
 * A failed move is said where the person is (judge 1.0, first time, finding
 * 5): a toast in words — what went wrong, that the session is still here —
 * with Try again and that computer in Settings; and the row's line wraps
 * instead of cutting the reason off.
 */
import { describe, expect, it } from "vitest";
import { moveFailedToast } from "../components/devices/MoveToMenu";
import { toastInput } from "../lib/toastLook";
import { code, css as cssOf } from "./sourceText";

describe("a failed move's toast", () => {
  it("says it in words: no status number, the computer named once, still here", () => {
    const w = moveFailedToast({ title: "billing-export", device: "mini", label: "mac-mini", error: "mac-mini refused the transfer (HTTP 501)" });
    expect(w).toEqual({
      title: "Couldn't move billing-export",
      message: "mac-mini refused the transfer. It's still here, untouched.",
      link: "mac-mini in Settings",
    });
    // The computer's name is never capitalised into another word.
    expect(moveFailedToast({ title: "api", device: "mini", label: "mac-mini", error: "mac-mini's MindFlock cannot receive files yet" }).message).toBe(
      "mac-mini's MindFlock cannot receive files yet. It's still here, untouched."
    );
    expect(moveFailedToast({ title: "api", device: "mini" }).message).toBe("It could not be reached. It's still here, untouched.");
  });

  it("offers Try again and the computer in Settings, from the event and from a refusal at once", () => {
    const src = code("components/devices/MoveToMenu.tsx");
    expect(src).toContain('action: { label: "Try again", onClick: () => requestMove(d.title, d.device, d.label || d.device) }');
    expect(src).toContain("link: { label: w.link, onClick: () => openDevicesFor({ device: d.device }) }");
    // One toast per session (its id), from the server's event and from a
    // move the server refused straight away.
    expect(src).toContain('id: "move-failed:" + d.title');
    expect(src).toMatch(/useMoves\.getState\(\)\.put\(\{ \.\.\.line, stage: "failed", error \}\);\s*sayMoveFailed\(/);
    const ev = code("components/EventToasts.tsx");
    expect(ev).toMatch(/ev\.subscribe\("placement\.move_failed"[\s\S]{0,300}sayMoveFailed\(/);
    // The rollback's own toast shares its id: one toast, not two.
    expect(ev).toMatch(/didn't finish — it is still here, untouched[\s\S]{0,120}id: "move-failed:" \+ \(d\.session \|\| ""\)/);
  });

  it("ui/Toast draws the link under the words; Settings scrolls to that computer's row", () => {
    const item = toastInput("Couldn't move api to mac-mini", { message: "It refused.", link: { label: "mac-mini in Settings", onClick: () => {} } });
    expect(item.link?.label).toBe("mac-mini in Settings");
    expect(item.icon).toBe("st-failed");
    expect(code("components/ui/Toast.tsx")).toContain('className="ui-toast-link linklike"');
    expect(code("components/settings/screens/Devices.tsx")).toContain("'[data-member=\"' + key + '\"], [data-candidate=\"' + key + '\"]'");
  });

  it("the row's line wraps on a failure instead of cutting the reason off", () => {
    const css = cssOf("components/devices/MoveToMenu.css");
    expect(css).toMatch(/\.inst \.row-l2 > \.lineage\.move-line\.is-failed,[\s\S]*?white-space: normal;/);
    expect(css).toMatch(/-webkit-line-clamp: 3;/);
  });
});
