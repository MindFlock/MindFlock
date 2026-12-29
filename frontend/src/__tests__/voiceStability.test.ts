/**
 * The desktop voice held to what it promises in the moments nobody plans for
 * (the stability sweep, 2026-11-12).
 *
 * The mic is push to talk through the Talk event: in "Hold to talk" a press
 * starts the listen and the release ends it. A pointer the browser cancels
 * (a touch turned into a scroll, a pen lifted off the edge) never sends its
 * release, so the top-bar mic ends the hold on pointercancel. (The ask
 * pop-up had a mic of its own; the pop-up is gone, w138.)
 */
import { describe, expect, it } from "vitest";
import { code } from "./sourceText";

describe("the top-bar mic", () => {
  it("ends a hold when the pointer is cancelled", () => {
    const MIC = code("components/TopBarMic.tsx");
    expect(MIC).toMatch(/onPointerCancel=\{\(\) => \{\s*if \(!holding\.current\) return;\s*holding\.current = false;\s*finish\(\);/);
  });
});
