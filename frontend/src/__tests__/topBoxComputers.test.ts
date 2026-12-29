/* The top box reaches every computer (wave 1.35): every line and every
 * receipt says where it goes when there is more than one computer, and the
 * place picker's choice goes with the preview and with Enter. Backend:
 * core/computer_words.py, routes/dispatch.py; docs/web-ui.md "On another
 * computer". */
import { describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

const api = vi.fn();
vi.mock("../api/client", () => ({ api, ApiError: class extends Error {} }));

const SP = await import("../components/omnibox/serverPlaces");
const T = await import("../components/omnibox/thoughts");
const PC = await import("../components/omnibox/placeChoice");
const DSP = await import("../components/dispatch/Dispatch");

describe("a line says where it goes", () => {
  it("a session on another computer: its own name and its computer", () => {
    const p = SP.placeOf({ kind: "session", title: "ml-rig-2023-1::trainer", device_label: "ML-Rig-2023" })!;
    expect(T.placeWords(p)).toBe("trainer on ML-Rig-2023");
    expect(T.choiceWords(p)).toBe("Send to trainer on ML-Rig-2023");
  });
  it("new work on another computer, in the project as it is named here", () => {
    const p = SP.placeOf({ kind: "new", title: "fix-cache", device: "ml-rig-2023-1", device_label: "ML-Rig-2023", repo_here: { path: "/r/shop", name: "shop" } })!;
    expect(T.placeWords(p)).toBe("New session on ML-Rig-2023 · in shop");
    expect(T.choiceWords(p)).toBe("New session on ML-Rig-2023 · in shop");
  });
  it("this computer is said only when the server marks it (other computers exist)", () => {
    expect(T.placeWords(SP.placeOf({ kind: "new", here: true })!)).toBe("New session on this computer");
    expect(T.placeWords(SP.placeOf({ kind: "new" })!)).toBe("New session");
    expect(T.placeWords(SP.placeOf({ kind: "session", title: "api-auth", here: true })!)).toBe("api-auth on this computer");
    expect(T.placeWords(SP.placeOf({ kind: "session", title: "api-auth" })!)).toBe("api-auth");
  });
  it("kept until a computer is back", () => {
    expect(T.choiceWords(SP.placeOf({ kind: "new", device: "old-rig", device_label: "old-rig", when_back: true })!)).toBe("Start on old-rig when it is back");
    expect(T.choiceWords(SP.placeOf({ kind: "session", title: "mac-mini::docs", device_label: "Sam's Mac mini", when_back: true })!)).toBe("Send when Sam's Mac mini is back");
  });
});

describe("the box's Enter line says the computer", () => {
  it("for a session here and one there", async () => {
    const TB = await import("../components/omnibox/TopBox");
    const here = { quote: "x", text: "x", to: SP.placeOf({ kind: "session", title: "flaky-ci", here: true })!, why: "", choices: [] };
    expect(TB.enterLine("one", here as never, true)).toBe("→ flaky-ci on this computer");
    const there = { quote: "x", text: "x", to: SP.placeOf({ kind: "session", title: "mac-mini::docs-search", device_label: "mac-mini" })!, why: "", choices: [] };
    expect(TB.enterLine("one", there as never, true)).toBe("→ docs-search on mac-mini");
  });
});

describe("the receipt says where it went", () => {
  it("names the computer", () => {
    expect(DSP.placeLabel({ kind: "session", title: "ml-rig-2023-1::trainer", device_label: "ML-Rig-2023" })).toBe("trainer on ML-Rig-2023");
    expect(DSP.choiceLabel({ kind: "session", title: "ml-rig-2023-1::trainer", device_label: "ML-Rig-2023" })).toBe("Send to trainer on ML-Rig-2023");
    expect(DSP.placeLabel({ kind: "new", device: "ml-rig-2023-1", device_label: "ML-Rig-2023" })).toBe("New session on ML-Rig-2023");
    expect(DSP.placeLabel({ kind: "new", here: true })).toBe("New session on this computer");
    expect(DSP.choiceLabel({ kind: "new", device: "old-rig", device_label: "old-rig", when_back: true })).toBe("Start on old-rig when it is back");
  });
  it("a piece that waits for its computer, and one on a queue there", () => {
    expect(DSP.movingWords({ state: "later", to: { kind: "new", device: "old-rig", device_label: "old-rig" } })).toBe("waits for old-rig");
    expect(DSP.movingWords({ state: "queued", to: { kind: "session", title: "ml-rig-2023-1::trainer" } })).toBe("in its queue there");
    expect(DSP.movingWords({ state: "queued", to: { kind: "session", title: "api-auth" } })).toBe("in its queue");
  });
});

describe("the place picker", () => {
  it("goes with the preview and with Enter, and changes the preview's key", () => {
    PC.usePlaceChoice.getState().set("ml-rig-2023-1");
    expect(PC.choiceField()).toEqual({ computer: "ml-rig-2023-1" });
    const there = SP.previewKey("fix it", null);
    PC.usePlaceChoice.getState().reset();
    expect(PC.choiceField()).toEqual({});
    expect(SP.previewKey("fix it", null)).not.toBe(there);
    expect(code("components/omnibox/serverPlaces.ts")).toContain("...choiceField() }, signal }");
    expect(code("components/dispatch/dispatchStore.ts")).toContain("usePlaceChoice.getState().reset();");
  });
  it("sits under the field, outside its row, and only with other computers", () => {
    const box = code("components/omnibox/TopBox.tsx");
    expect(box.indexOf("<PlacePicker text={text} guest={guest} />")).toBeGreaterThan(box.indexOf("<Kbd>Esc</Kbd>"));
    expect(box.indexOf("<PlacePicker text={text} guest={guest} />")).toBeLessThan(box.indexOf('<div className="tbx-body"'));
    const picker = code("components/omnibox/PlacePicker.tsx");
    expect(picker).toContain("if (guest || !text.trim() || !others.length) return null;");
  });
});
