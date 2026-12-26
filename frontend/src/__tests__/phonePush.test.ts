/** Settings › Your phone › Notifications to the app (PhonePush.tsx,
 * api/phonePush.ts): the words for each state of GET /api/mobile/push, the
 * phones it lists, when Send a test can be pressed, and the relay's
 * paragraph in the card's More options. The relay paragraph and the version
 * message are held to the relay's own text by
 * tests/unit/test_notify_app_screen.py. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("../api/client", () => ({ api: vi.fn(() => new Promise(() => {})) }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const g = globalThis as Record<string, unknown>;
g.window ??= {
  isSecureContext: true,
  location: { hash: "" },
  addEventListener: () => {},
  removeEventListener: () => {},
};
g.document ??= {
  documentElement: {
    getAttribute: () => null,
    classList: { contains: () => false },
  },
  getElementById: () => null,
  addEventListener: () => {},
  removeEventListener: () => {},
};
const store: Record<string, string> = {};
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (k in store ? store[k] : null),
  setItem: (k: string, v: string) => {
    store[k] = String(v);
  },
  removeItem: (k: string) => {
    delete store[k];
  },
});

const { pushStateLine, phonePushWords, testResultWords, pushSetUp, VERSION_MESSAGE, RELAY_SEES, RELAY_SEES_TITLE } = await import("../api/phonePush");
const { PhonePush, appPhones, testBlocked, PUSH_MORE_SUMMARY } = await import("../components/settings/screens/PhonePush");
const { SettingsCtx } = await import("../components/settings/useSettings");

type Status = Parameters<typeof pushStateLine>[0] & object;
const base: Status = {
  on: true,
  relay_set: false,
  relay_problem: "",
  elsewhere: "",
  phones: [],
};
const phone = {
  phone_id: "p1",
  name: "Ethan's iPhone",
  push: true,
  held: false,
  version_message: false,
  last_ok_at: null,
  last_problem: "",
};

describe("what the card says", () => {
  it("no address set (1.0 ships none): calm, no error", () => {
    expect(pushStateLine(base)).toBe("Notifications to the app aren't set up yet");
    expect(pushSetUp(base)).toBe(false);
    // A phone's own state means nothing yet; the version message still shows.
    expect(
      phonePushWords(
        {
          ...phone,
          last_problem: "This phone was paired without notifications.",
        },
        () => "",
        false
      )
    ).toEqual({ help: "", note: "" });
    expect(phonePushWords({ ...phone, version_message: true }, () => "", false)).toEqual({ help: "Not getting notifications", note: VERSION_MESSAGE });
    expect(testBlocked(base, phone)).toBe("Works once notifications to the app are set up");
  });

  it("on, off, a refused address, another server sending", () => {
    expect(pushStateLine({ ...base, relay_set: true })).toBe("On: the app gets notifications even when it is closed");
    expect(pushStateLine({ ...base, relay_set: true, on: false })).toBe("Off: nothing is sent to the app");
    expect(
      pushStateLine({
        ...base,
        relay_problem: "The address must start with https://.",
      })
    ).toBe("The address must start with https://.");
    expect(
      pushStateLine({
        ...base,
        relay_set: true,
        elsewhere: "Another MindFlock on this computer sends them.",
      })
    ).toBe("Another MindFlock on this computer sends them.");
    expect(testBlocked({ ...base, relay_set: true, on: false }, phone)).toBe("Notifications to the app are off");
    expect(testBlocked({ ...base, relay_set: true }, phone)).toBe("");
  });

  it("a phone: when one last went, and its last problem in full under the row", () => {
    const rel = () => "5 minutes ago";
    // A whole sentence goes under the row, read in full; the row keeps one short line.
    expect(phonePushWords({ ...phone, last_ok_at: 1, last_problem: "The push relay could not be reached." }, rel)).toEqual({
      help: "Last notification sent 5 minutes ago",
      note: "The push relay could not be reached.",
    });
    expect(phonePushWords({ ...phone, last_ok_at: 1 }, rel)).toEqual({ help: "Last notification sent 5 minutes ago", note: "" });
    expect(phonePushWords(phone, rel)).toEqual({ help: "No notification sent yet", note: "" });
    expect(phonePushWords({ ...phone, push: false, last_problem: "This phone was paired without notifications." }, rel).help).toBe("Not getting notifications");
  });

  it("the test's result beside its button", () => {
    expect(testResultWords({ ok: true, result: "sent", problem: "" }, "")).toBe("Sent. Look at your phone.");
    expect(
      testResultWords(
        {
          ok: false,
          result: "failed",
          problem: "The push relay could not deliver the last notification.",
        },
        ""
      )
    ).toBe("The push relay could not deliver the last notification.");
    expect(testResultWords(null, "One test every 10 seconds; try again in 4 s.")).toBe("One test every 10 seconds; try again in 4 s.");
    expect(testResultWords(null, "")).toBe("");
  });

  it("lists only phones paired from the app, or all when their kinds can't be read", () => {
    const st = {
      ...base,
      phones: [phone, { ...phone, phone_id: "p2", name: "Phone page" }],
    };
    const paired = [
      {
        id: "p1",
        name: "",
        created: 0,
        last_seen: 0,
        via: "ticket" as const,
        kind: "app" as const,
      },
      {
        id: "p2",
        name: "",
        created: 0,
        last_seen: 0,
        via: "ticket" as const,
        kind: "browser" as const,
      },
    ];
    expect(appPhones(st, paired).map((p) => p.phone_id)).toEqual(["p1"]);
    expect(appPhones(st, null).map((p) => p.phone_id)).toEqual(["p1", "p2"]);
  });
});

describe("the card", () => {
  const model = {
    settings: {},
    status: "ok",
    reload: async () => {},
    saveField: async () => true,
    saveGroup: async () => true,
    saveGroups: async () => true,
    get: () => undefined,
  };
  const html = renderToStaticMarkup(createElement(SettingsCtx.Provider, { value: model as never }, createElement(PhonePush, { active: true })));

  it("has the switch, and the relay's address and paragraph under More options", () => {
    expect(html).toContain('id="phone-push"');
    expect(html).toContain('data-setting="notifications.app_push"');
    expect(html).toContain('data-setting="notifications.app_push_relay"');
    const esc = (t: string) => t.replace(/'/g, "&#x27;").replace(/"/g, "&quot;");
    expect(html).toContain(esc(PUSH_MORE_SUMMARY));
    expect(html).toContain(">" + RELAY_SEES_TITLE + "<");
    expect(html).toContain(esc(RELAY_SEES));
    // No error while it loads.
    expect(html).toContain("Checking…");
    expect(html).not.toMatch(/couldn.t|failed|error/i);
  });
});
