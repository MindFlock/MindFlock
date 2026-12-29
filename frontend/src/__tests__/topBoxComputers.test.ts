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
    const tag = "<PlacePicker text={text} guest={guest} pieces={placed.ready ? placed.pieces : null} failed={placed.failed} />";
    expect(box.indexOf(tag)).toBeGreaterThan(box.indexOf("<Kbd>Esc</Kbd>"));
    expect(box.indexOf(tag)).toBeLessThan(box.indexOf('<div className="tbx-body"'));
    const picker = code("components/omnibox/PlacePicker.tsx");
    expect(picker).toContain("const view = guest || !text.trim() || !others.length ? null : pickerView(pieces, failed, computer, others);");
    expect(picker).toContain("if (!view) return null;");
  });
});

describe("the place picker agrees with the lines", () => {
  const others = [{ device: "mac-mini", host: "mac-mini" }, { device: "ml-rig-2023-1", host: "ML-Rig-2023" }];
  const line = (to: unknown, extra: Record<string, unknown> = {}) => ({ quote: "q", text: "q", to, why: "", choices: [], ...extra }) as never;
  const fresh = { kind: "new", why: "" };
  const onMini = { where: { key: "mac-mini", label: "mac-mini", here: false } };
  it("shows the computer the words say, and why", () => {
    expect(PC.pickerView([line({ ...fresh, computer: "mac-mini" }, onMini)], false, "", others)).toEqual({ key: "mac-mini", label: "mac-mini", why: "from your words" });
    // A line held for that computer (offline, its project not there) too.
    expect(PC.pickerView([line(null, { ...onMini, choices: [fresh] })], false, "", others)?.label).toBe("mac-mini");
  });
  it("shows a pick over the words", () => {
    expect(PC.pickerView([line({ ...fresh, computer: "mac-mini" }, onMini)], false, PC.HERE_CHOICE, others)).toEqual({ key: "here", label: "This computer", why: "" });
    expect(PC.pickerView([line(fresh)], false, "ml-rig-2023-1", others)?.label).toBe("ML-Rig-2023");
  });
  it("this computer when the words say none; each line when they disagree", () => {
    expect(PC.pickerView([line(fresh)], false, "", others)).toEqual({ key: "here", label: "This computer", why: "" });
    expect(PC.pickerView([line(fresh), line({ ...fresh, computer: "mac-mini" }, onMini)], false, "", others)?.label).toBe("Where each line says");
  });
  it("hides when every line goes to a session that exists, and while the lines are not in", () => {
    expect(PC.pickerView([line({ kind: "session", title: "api-auth", how: "name", why: "", confidence: "" })], false, "", others)).toBeNull();
    expect(PC.pickerView(null, false, "", others)).toBeNull();
    expect(PC.pickerView(null, true, "", others)?.label).toBe("This computer"); // offline: Enter sends the text alone
  });
  it("keeps the server's where on each line", () => {
    const p = SP.pieceOf({ quote: "x", text: "x", to: { kind: "new", title: "x", device: "mac-mini" }, where: { key: "mac-mini", label: "mac-mini", here: false } });
    expect(p.where).toEqual({ key: "mac-mini", label: "mac-mini", here: false });
  });
});

describe("the field's focus", () => {
  it("one quiet style at every width: no ring of its own, the head's line says it", () => {
    const css = code("components/omnibox/topBox.css");
    expect(css).toMatch(/\.tbx \.tbx-field:focus-visible \{\s*outline: none;\s*\}/);
    // base.css's field ring is !important in an earlier layer: no component
    // sheet can take it off, so it leaves the field out itself.
    expect(code("styles/base.css")).toMatch(/:not\([^)]*\.tbx-field[^)]*\):focus-visible \{\s*outline: 2px solid var\(--ring\) !important;/);
    expect(css).toMatch(/\.tbx-head:focus-within \{\s*border-bottom-color: var\(--ring\);\s*\}/);
    expect(css).not.toMatch(/@media[^{]*\{[^}]*\.tbx-field/);
  });
});

describe("a row's Change menu", () => {
  it("puts focus back in the field after a pick, so Enter sends", () => {
    const box = code("components/omnibox/TopBox.tsx");
    const pick = box.slice(box.indexOf("onPick={(key, place) => {"));
    const body = pick.slice(0, pick.indexOf("}}"));
    // Focused inside the pick: the menu (ui/placement useReturnFocus) gives
    // focus back to the trigger only when focus is still inside it.
    expect(body).toContain("setPicks((m) => ({ ...m, [key]: place }));");
    expect(body).toContain("fieldRef.current?.focus({ preventScroll: true });");
    expect(code("components/ui/Menu.tsx")).toMatch(/closeAll\("select"\);\s*item\.onSelect\?\.\(\);/);
  });
});
