/** A tab the app opens by itself (a PR that just opened: lib/stage's follow,
 * Open PR, Merge on GitHub) never opens while the person is typing. The
 * answer comes seconds after the click; a new tab takes the keyboard, and the
 * letters typed next went to it: Home's box lost "po " of a line typed as a
 * PR arrived (round8 walk, a slow runner). Then the toast offers the link and
 * a click opens it. */
import { afterEach, describe, expect, it, vi } from "vitest";

const toast = vi.fn();
vi.mock("../lib/toast", () => ({ toast: (...a: unknown[]) => toast(...a), retractToast: vi.fn() }));

const { offerUrl } = await import("../lib/sessionActions");

function rig(active: { tagName: string; isContentEditable?: boolean } | null) {
  const open = vi.fn(() => ({}));
  vi.stubGlobal("window", { open });
  vi.stubGlobal("document", { activeElement: active });
  return open;
}

afterEach(() => {
  vi.unstubAllGlobals();
  toast.mockReset();
});

describe("offerUrl", () => {
  it("opens the tab when nobody is typing", () => {
    const open = rig({ tagName: "BUTTON" });
    offerUrl("https://example.test/pr/401", "PR opened for csv-polish");
    expect(open).toHaveBeenCalledWith("https://example.test/pr/401", "_blank");
    expect(toast.mock.calls[0][0]).toBe("PR opened for csv-polish");
  });

  it.each([
    ["Home's box or any text box", { tagName: "TEXTAREA" }],
    ["a one-line field", { tagName: "INPUT" }],
    ["a picker", { tagName: "SELECT" }],
    ["an editable block", { tagName: "DIV", isContentEditable: true }],
  ])("does not open it while the keyboard is in %s: the toast offers it", (_where, el) => {
    const open = rig(el);
    offerUrl("https://example.test/pr/401", "PR opened for csv-polish", "answer:csv-polish");
    expect(open).not.toHaveBeenCalled();
    const [msg, opts] = toast.mock.calls[0];
    expect(msg).toBe("PR opened for csv-polish — click to open");
    expect(opts.id).toBe("answer:csv-polish");
    opts.onClick();
    expect(open).toHaveBeenCalledWith("https://example.test/pr/401", "_blank");
  });
});
