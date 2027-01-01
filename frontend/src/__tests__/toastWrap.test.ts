/** A toast wraps to three lines at most, and nothing it says goes missing
 * (judge 7 newcomer 3: "Nothing to take back. Z takes back N…" was cut to
 * one line, with no way to read the rest). */

import { describe, expect, it } from "vitest";
import { createElement as h } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { css, code } from "./sourceText";
import { Toast, toastText } from "../components/ui/Toast";
import { foldedToastRow } from "../components/NotificationsBell";

describe("a toast's words", () => {
  const sheet = css("components/ui/dialog.css");
  it("wrap to three lines: the bold line alone three, two over a muted line of one", () => {
    expect(sheet).toMatch(/\.ui-toast-title \{[^}]*-webkit-line-clamp: 3;[^}]*white-space: normal;/);
    expect(sheet).not.toMatch(/\.ui-toast-title \{[^}]*white-space: nowrap;/);
    expect(sheet).toMatch(/\.ui-toast:has\(\.ui-toast-msg\) \.ui-toast-title \{[^}]*-webkit-line-clamp: 2;/);
    expect(sheet).toMatch(/\.ui-toast-msg \{[^}]*-webkit-line-clamp: 1;/);
  });
  it("words past that show whole on hover, and the toast ends in the bell, which keeps every word", () => {
    const src = code("components/ui/Toast.tsx");
    expect(src).toContain('title={cut ? toastText(item) : undefined}');
    expect(src).toContain('else if (cutNow.current && fold.current) fold.current("expired");');
    expect(toastText({ title: "Marked reviewed", message: "Committing it on csv-polish" })).toBe("Marked reviewed — Committing it on csv-polish");
    // The bell's row is the same whole text.
    const row = foldedToastRow({ id: "t", title: "Marked reviewed", message: "Committing it on csv-polish" }, 0);
    expect(row.text).toBe("Marked reviewed — Committing it on csv-polish");
  });
  it("a short toast is not marked cut and carries no title", () => {
    const html = renderToStaticMarkup(h(Toast, { item: { id: "t", title: "Started api-auth" }, onDismiss: () => {} }));
    expect(html).toContain('class="ui-toast"');
    // Its id is on it (the walk tells one answer's toast by it); no cut
    // mark, no title.
    expect(html).toMatch(/<div class="ui-toast" data-toast-id="t" role="status">/);
  });
});
