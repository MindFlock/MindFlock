// Flow polish seams: pieces two workers each owned half of.
import { describe, expect, it } from "vitest";
import { notifFromEvent, notifiedLink } from "../components/NotificationsBell";

describe("a route's Notify stop shows in the bell", () => {
  const env = (data: Record<string, unknown>) =>
    ({ event: "flight.notified", session: "fix-login", data, seq: 1, at: 0 }) as never;

  it("lists the author's text", () => {
    const row = notifFromEvent(env({ id: "f_1", text: "PR is up — take a look", phone: false, why: "phone notifications are off" }));
    expect(row?.text).toBe("PR is up — take a look");
    expect(row?.cls).toBe("n-info");
  });

  it("a note with a link gets one button that opens it (Start right's See it working)", () => {
    const row = notifFromEvent(env({ id: "f_2", text: "Add a health endpoint: finished and checked. See it working.", link: "/api/start-right/proof/health-endpoint" }));
    expect(row?.action?.label).toBe("See it working");
    expect(notifFromEvent(env({ id: "f_3", text: "PR is up" }))?.action).toBeUndefined();
  });

  it("only an app path or an http(s) address is a link", () => {
    expect(notifiedLink("/api/start-right/proof/a")).toBe("/api/start-right/proof/a");
    expect(notifiedLink("https://mf.example.test/x")).toBe("https://mf.example.test/x");
    expect(notifiedLink("javascript:alert(1)")).toBe("");
    expect(notifiedLink("//evil.test/x")).toBe("");
  });

  it("an empty text makes no row", () => {
    expect(notifFromEvent(env({ id: "f_1", text: "  " }))).toBeNull();
  });
});
