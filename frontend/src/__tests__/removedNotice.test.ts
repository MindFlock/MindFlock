/** Recently closed says once what the age rule took off the list (GET
 * /api/recent `removed_notice`), web and phone, until Dismiss posts /seen. */

import { describe, expect, it } from "vitest";
import { removedNoticeText } from "../components/dialogs/recentRows";
import DIALOG from "../components/dialogs/RecentDialog.tsx?raw";
import MOBILE from "../../../backend/web/static/mobile.js?raw";

const WORDS = "104 closed sessions with nothing left to reopen were removed from this list";

describe("the removed-rows notice", () => {
  it("is the server's words as one sentence, nothing when there is nothing to say", () => {
    expect(removedNoticeText({ count: 104, at: 1, words: WORDS })).toBe(WORDS + ".");
    expect(removedNoticeText(null)).toBe("");
    expect(removedNoticeText(undefined)).toBe("");
    expect(removedNoticeText({ count: 0, at: 0, words: " " })).toBe("");
  });

  it("the web shows it at the top with Dismiss, which posts /seen and hides it at once", () => {
    const top = DIALOG.indexOf('className="recent-notice"');
    expect(top).toBeGreaterThan(0);
    expect(top).toBeLessThan(DIALOG.indexOf('<div className="dlg-filter-row">'));
    expect(DIALOG).toContain('api("/api/recently-closed/removed-notice/seen", { method: "POST" })');
    expect(DIALOG).toContain("setNoticeSeen(true);");
  });

  it("the phone reads it when its closed list opens and says it above the rows", () => {
    expect(MOBILE).toContain('fetch("/api/recent")');
    expect(MOBILE).toContain("var n = j && j.removed_notice;");
    expect(MOBILE).toContain('fetch("/api/recently-closed/removed-notice/seen", {');
    expect(MOBILE).toContain("recentListEl.parentNode.insertBefore(recentNoticeEl, recentListEl);");
    const open = MOBILE.slice(MOBILE.indexOf("  function openRecentSheet() {"));
    expect(open.slice(0, open.indexOf("\n  }\n"))).toContain("recentNoticeSync(seq);");
  });
});
