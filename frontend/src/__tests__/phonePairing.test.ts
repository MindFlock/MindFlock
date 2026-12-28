/** Settings → Your phone → "Each phone signs in on its own"
 * (screens/PhonePairing.tsx, api/phones.ts) and the ticket QR's wording on
 * the Your phone steps (screens/Mobile.tsx).
 *
 * What is pinned: the status line says what is in force (off, on but the
 * sign-in gate is off, on with N phones); the QR is fetched again a minute
 * before its ticket dies and never in a tight loop; last-seen reads as
 * words; the list draws each phone with Rename and an inline Sign out (no
 * window.confirm: the desktop app has none); the switch talks to PUT
 * /api/mobile/pairing. The vitest environment is node, so views are checked
 * through react-dom/server. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import PAIRING_SRC from "../components/settings/screens/PhonePairing.tsx?raw";

const api = vi.fn();
vi.mock("../api/client", () => ({ api }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));
vi.mock("../lib/clipboard", () => ({ copyText: vi.fn(async () => true) }));
vi.mock("../state/queries", () => ({ useConfig: () => ({ data: undefined }) }));

const { PhoneList, PhonePairing, lastSeenText, pairingStatusText, ticketRefreshDelayMs, PAIRING_LABEL } = await import(
  "../components/settings/screens/PhonePairing"
);
const { signInHint } = await import("../components/settings/screens/Mobile");
const phonesApi = await import("../api/phones");

const state = (o: Partial<import("../api/phones").PairingState> = {}) => ({
  enabled: false,
  live: false,
  auth_enabled: true,
  phones: 0,
  ttl_s: 600,
  ...o,
});

describe("the status line", () => {
  it("says what is in force", () => {
    expect(pairingStatusText(state())).toMatch(/^Off: all your phones share this computer's one access token/);
    expect(pairingStatusText(state({ enabled: true, auth_enabled: false }))).toMatch(/sign-in is off on this computer/);
    expect(pairingStatusText(state({ enabled: true, live: true }))).toBe("On. No phone has paired yet.");
    expect(pairingStatusText(state({ enabled: true, live: true, phones: 1 }))).toBe("On. 1 phone paired.");
    expect(pairingStatusText(state({ enabled: true, live: true, phones: 3 }))).toBe("On. 3 phones paired.");
  });
});

describe("the ticket QR", () => {
  it("is fetched again a minute before it expires, never in a tight loop", () => {
    expect(ticketRefreshDelayMs(1600, 1000)).toBe(545_000);
    expect(ticketRefreshDelayMs(1050, 1000)).toBe(5_000);
    expect(ticketRefreshDelayMs(900, 1000)).toBe(5_000);
  });
  it("says what scanning does", () => {
    expect(signInHint({ ticket: { expires_at: 1, ttl_s: 600 } })).toMatch(/^This QR signs in one phone, once\./);
    expect(signInHint({ ticket: null })).toMatch(/^Scanning signs the phone in\./);
    expect(signInHint(null)).toMatch(/access token/);
  });
});

describe("last seen", () => {
  it("reads as words", () => {
    expect(lastSeenText(0, 100)).toBe("never");
    expect(lastSeenText(100, 130)).toBe("just now");
    expect(lastSeenText(100, 100 + 60)).toBe("1 minute ago");
    expect(lastSeenText(100, 100 + 5 * 60)).toBe("5 minutes ago");
    expect(lastSeenText(100, 100 + 3 * 3600)).toBe("3 hours ago");
    expect(lastSeenText(100, 100 + 2 * 86400)).toBe("2 days ago");
  });
});

describe("the list", () => {
  const phones = [
    { id: "a1", name: "iPhone · Safari", created: 1, last_seen: 940, via: "ticket" as const },
    { id: "b2", name: "Pixel · Chrome", created: 1, last_seen: 0, via: "old-link" as const },
  ];
  const html = (inForce: boolean) =>
    renderToStaticMarkup(createElement(PhoneList, { phones, now: 1000, inForce, onChanged: () => {} }));

  it("draws each phone with Rename and Sign out", () => {
    const h = html(true);
    expect(h).toContain("iPhone · Safari");
    expect(h).toContain("Last seen 1 minute ago");
    expect(h).toContain("Pixel · Chrome");
    expect(h).toContain("Last seen never · moved from an old link");
    expect((h.match(/>Rename</g) || []).length).toBe(2);
    expect((h.match(/>Sign out…</g) || []).length).toBe(2);
    expect(h).not.toContain("mobile-phones-paused");
  });
  it("says the phones are paused while the switch or sign-in is off", () => {
    expect(html(false)).toContain("can&#x27;t sign in while the switch or sign-in is off");
  });
  it("never asks through window.confirm", () => {
    expect(PAIRING_SRC).not.toMatch(/\b(confirm|prompt|alert)\(/);
  });
});

describe("the switch", () => {
  it("renders unchecked and disabled until the state loads", () => {
    const h = renderToStaticMarkup(createElement(PhonePairing, { active: false, onChange: () => {} }));
    expect(h).toContain(PAIRING_LABEL);
    // The ui/Switch, named by its row's label.
    expect(h).toMatch(/<button type="button" role="switch" aria-checked="false" disabled="" class="ui-switch" aria-labelledby="[^"]+-label"/);
  });
  it("talks to PUT /api/mobile/pairing and the phone routes", async () => {
    api.mockResolvedValue({});
    await phonesApi.setPairing(true);
    expect(api).toHaveBeenLastCalledWith("/api/mobile/pairing", { method: "PUT", json: { enabled: true } });
    await phonesApi.revokePhone("a/1");
    expect(api).toHaveBeenLastCalledWith("/api/mobile/phones/a%2F1/revoke", { method: "POST" });
    await phonesApi.renamePhone("a1", "Kitchen");
    expect(api).toHaveBeenLastCalledWith("/api/mobile/phones/a1/rename", { json: { name: "Kitchen" } });
  });
});
