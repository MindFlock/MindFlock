/** The rail chip's short words (lib/railChip): the state's head word on the
 * chip — the word the phone's row and the bell start with — and the rest on
 * the row's second line or in the tooltip, so a chip is never cut to
 * "Needs you: Loo…" at the rail's default width. */

import { describe, expect, it } from "vitest";
import { railChipWords, waitHead } from "../lib/railChip";
import { REASON_LABEL, flightYouLabel, haltPointLabel } from "../lib/sessionState";
import rowSrc from "../components/sidebar/SidebarRow.tsx?raw";

const MOBILE_JS_RAW = import.meta.glob<string>("../../../backend/web/static/mobile.js", {
  query: "?raw",
  import: "default",
  eager: true,
});
const mobileSrc: string = Object.values(MOBILE_JS_RAW)[0] ?? "";

describe("railChipWords", () => {
  it("a route parked on you: Your step, the stop on the second line", () => {
    const label = flightYouLabel("Look at the screenshots");
    expect(label).toBe("Asks you: Look at the screenshots");
    expect(railChipWords(label)).toEqual({ chip: "Asks you", detail: label, line: true });
    // A row cached with the old words reads the same.
    expect(railChipWords("Needs you: Look at the screenshots")).toEqual({ chip: "Asks you", detail: label, line: true });
  });

  it("a route at its halt point: Paused, the stop on the second line", () => {
    expect(railChipWords(haltPointLabel("Open PR"))).toEqual({
      chip: "Paused",
      detail: "Paused before Open PR",
      line: true,
    });
    expect(railChipWords(REASON_LABEL.flight_paused).chip).toBe("Paused");
  });

  it("a usage limit: the table's word on the chip, why and when it lifts in the tooltip", () => {
    // "Waits · account limit" is longer than the rail's 17: the chip keeps
    // the table's word, the tooltip the rest (judge finding 4).
    expect(railChipWords("Waits · account limit, resumes 14:05")).toEqual({
      chip: "Waits",
      detail: "Waits · account limit · Resumes 14:05",
      line: false,
    });
    // A row cached before the rename reads the same.
    expect(railChipWords("Waiting on limit, resumes 14:05").chip).toBe("Waits");
  });

  it("a wait that fits the rail keeps its why on the chip", () => {
    expect(railChipWords("Waits · free slot")).toEqual({ chip: "Waits · free slot", detail: "", line: false });
    expect(railChipWords("Waits · memory").chip).toBe("Waits · memory");
    expect(railChipWords("Waits · agents starting")).toEqual({ chip: "Waits", detail: "Waits · agents starting", line: false });
    expect(waitHead("Waits · account limit, resumes 14:05")).toBe("Waits · account limit");
    expect(waitHead("Working")).toBe("");
  });

  it("keeps a glyph in front of a shortened end state", () => {
    expect(railChipWords("◌ Can't confirm it finished").chip).toBe("◌ Can't confirm");
  });

  it("leaves short words alone", () => {
    for (const w of ["Working", "Asks you", "Failed", "Review it", "Idle", "Needs you", "Paused by you", "Agent closed"])
      expect(railChipWords(w)).toEqual({ chip: w, detail: "", line: false });
  });

  it('every chip word fits the rail (≤ 17 characters: "Pre-commit failed")', () => {
    const labels = [
      flightYouLabel("Approve the merge into main after the review"),
      haltPointLabel("Push the branch to origin"),
      "Waits · account limit, resumes 23:59",
      "Waits · agents starting",
      "Waits · free slot",
      "◌ Can't confirm it finished",
      ...Object.values(REASON_LABEL),
    ];
    for (const l of labels) expect(railChipWords(l).chip.length, l).toBeLessThanOrEqual(17);
  });

  it("Waits for your approval: Waits on the chip, the whole word on the line", () => {
    expect(railChipWords("Waits for your approval")).toEqual({ chip: "Waits", detail: "Waits for your approval", line: true });
  });
});

describe("desktop and phone say the same words", () => {
  it("the phone's labels are the desktop's (static/mobile.js mirrors sessionState)", () => {
    const m = mobileSrc;
    expect(m.length).toBeGreaterThan(1000);
    for (const [k, v] of Object.entries(REASON_LABEL)) expect(m, k).toContain(`${k}: "${v}"`);
    // The head words the rail's chip keeps.
    expect(m).toContain('"Paused before " + pat');
    expect(m).toContain('REASON_LABEL.flight_you + ": " + t');
  });
});

describe("the row uses it", () => {
  it("shortens the card's chip; the second line is the ask or the task, never a state word", () => {
    const row = rowSrc as string;
    expect(row).toContain("const chipWords = railChipWords(chipFull.label);");
    // Pass-1 M5: the yellow status subtitle that repeated the chip is gone;
    // the 1.0 row's line 2 is the card's short line or the task (SPEC §5.2).
    expect(row).not.toContain("chip-line");
    expect(row).toContain("<TaskLine inst={inst} name={shown} />");
    expect(row).toContain('className="lineage row-ask"');
  });
});
