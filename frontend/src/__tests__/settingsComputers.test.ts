/** Settings › Your computers, Your phone and People on cards (SPEC §9.3,
 * T-069).
 *
 * Pinned here:
 *  - Your computers opens on This computer and the roster, never on the
 *    Tailscale plumbing: that, the far-away switch, the shared link and Add
 *    over SSH are drill-ins of their own, as are Settings sync and Update
 *    rollout; the "When this computer runs short" slot (T-110) follows;
 *  - Add a computer sits on the roster card's head;
 *  - Your phone leads with getting the iPhone app, then the QR with its one
 *    sentence; phones sign out here;
 *  - People's master switch is on top, the relay settings in More options.
 *
 * The Devices screens draw nothing until the fleet answers and the node test
 * environment has no DOM to run their effects, so their order is read from
 * the source; Your phone renders. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");

vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {}, removeItem: () => {} });
vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})), ApiError: class extends Error {} }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const DEVICES = code("components/settings/screens/Devices.tsx");
const REACH = code("components/settings/screens/DevicesAnywhere.tsx");
const NAV = code("components/settings/SettingsDialog.tsx");
const PEOPLE = code("components/settings/screens/PeerLinks.tsx");

/** The JSX the Devices screen returns once the fleet has answered. */
const SCREEN = (() => {
  const start = DEVICES.indexOf("export function Devices(p: ScreenProps)");
  const end = DEVICES.indexOf("\nfunction ", start);
  const body = DEVICES.slice(start, end < 0 ? undefined : end);
  return body.slice(body.indexOf("const self = st.members.find"));
})();

describe("Your computers opens on This computer and the roster (the ticket's acceptance)", () => {
  it("the first card is This computer, then Your other computers, then joining; the runs-short slot and the rest after", () => {
    const at = (s: string) => {
      const i = SCREEN.indexOf(s);
      expect(i, s).toBeGreaterThan(-1);
      return i;
    };
    const order = [
      'id="devices-this-device"',
      'id="devices-roster"',
      'id="devices-join"',
      '<div id="devices-runs-short" data-slot="runs-short">',
      "<DevicesAdvanced ",
      "<PersonCard />",
    ].map(at);
    expect(order).toEqual([...order].sort((a, b) => a - b));
    // No card before This computer: only the alerts that need an answer.
    expect(SCREEN.slice(0, SCREEN.lastIndexOf("<Card", at('id="devices-this-device"')))).not.toContain("<Card");
  });

  it("no Tailscale plumbing on the screen itself: it is the Reach from anywhere drill-in", () => {
    for (const mod of ["TailscaleCard", "SharedLink", "DevicesAnywhere", "DevicesSsh"])
      expect(DEVICES, mod).not.toMatch(new RegExp(`from "\\./${mod}"`));
    expect(REACH).toMatch(/export function DevicesReach\(p: ScreenProps\) \{[\s\S]*?<TailscaleCard[\s\S]*?<DevicesAnywhere[\s\S]*?<SharedLinkCard/);
  });

  it("the drill-ins are rows at the section's foot, each its own page", () => {
    expect(NAV).toMatch(
      /parts: \[\s*\{ screen: "devices", bare: true \},\s*\{ screen: "devicesync", title: "Settings sync", drill: true \},\s*\{ screen: "devicereach", title: "Reach from anywhere", drill: true \},\s*\{ screen: "devicessh", title: "Add over SSH", drill: true \},\s*\{ screen: "devicerollout", title: "Update rollout", drill: true \},?\s*\]/
    );
    for (const [key, el] of [
      ["devicesync", "DevicesSync"],
      ["devicereach", "DevicesReach"],
      ["devicessh", "DevicesSshScreen"],
      ["devicerollout", "DevicesRollout"],
    ])
      expect(NAV, key).toMatch(new RegExp(`\\{ key: "${key}", label: "[^"]+", (lede: "[^"]*", )?el: \\(p\\) => <${el} \\{\\.\\.\\.p\\} \\/>`));
  });

  it("Add a computer is the roster card's action", () => {
    expect(SCREEN).toMatch(/id="devices-roster"\s*title="Your other computers"\s*action=\{[\s\S]{0,400}id="devices-invite-new"[\s\S]{0,400}Add a computer/);
    // It opens the one dialog with one code (T-145), not a code inline.
    expect(SCREEN).toMatch(/id="devices-invite-new"[\s\S]{0,120}onClick=\{openAddComputer\}/);
  });

  it("a paused sync says so on the screen and opens its drill-in", () => {
    expect(SCREEN).toMatch(/id="devices-sync-paused"[\s\S]{0,600}p\.gotoScreen\("devicesync"\)/);
  });
});

describe("Your phone leads with the iPhone app, then the QR (SPEC §9.3)", () => {
  it("the phone card first (the app once it is out); the pairing card says the one sentence", async () => {
    const { Mobile, SCAN_LINE } = await import("../components/settings/screens/Mobile");
    const { SettingsCtx } = await import("../components/settings/useSettings");
    expect(SCAN_LINE).toBe("Scan this with your iPhone's camera or in the MindFlock app.");
    const g = globalThis as Record<string, unknown>;
    g.window ??= {};
    const html = renderToStaticMarkup(
      createElement(
        QueryClientProvider,
        { client: new QueryClient() },
        createElement(
          SettingsCtx.Provider,
          { value: { get: () => undefined, saveField: () => {} } as never },
          createElement(Mobile as never, { active: false, gotoScreen: () => {} } as never)
        )
      )
    );
    const cards = [...html.matchAll(/<section id="([^"]+)" class="ui-card-wrap"/g)].map((m) => m[1]);
    expect(cards.slice(0, 2)).toEqual(["mobile-get-app", "mobile-pair"]);
    // No App Store address exists yet (TestFlight first, OD-72): the card
    // offers the phone's browser, with no button to a page that isn't there
    // and no "Get MindFlock for iPhone" heading that offers nothing
    // (newcomer judge 3, line 16).
    const { IPHONE_APP_URL } = await import("../components/settings/screens/Mobile");
    if (!IPHONE_APP_URL) {
      expect(html).toContain("Open MindFlock in your phone&#x27;s browser");
      expect(html).toContain("Pair it below. The iPhone app is not out yet");
      expect(html).not.toContain("Get MindFlock for iPhone");
      expect(html).not.toContain(">App Store<");
    } else {
      expect(html).toContain("Get MindFlock for iPhone");
      expect(html).toContain("Or open this page in any phone&#x27;s browser");
      expect(html).toContain(">App Store<");
    }
    expect(code("components/settings/screens/Mobile.tsx")).toMatch(/IPHONE_APP_URL \? "Or open this page in any phone's browser"/);
  });

  it("each phone signs out here, asked first", () => {
    const src = code("components/settings/screens/PhonePairing.tsx");
    expect(src).toMatch(/id="mobile-pairing"/);
    expect(src).toContain("Sign out…");
  });
});

describe("People: the master switch on top, relay settings in More options", () => {
  it("Connections to people heads the first card; the relay fields sit in its fold", () => {
    const card = PEOPLE.slice(PEOPLE.indexOf("function PeopleCard"));
    // ui/Card takes the fold as its `more` prop and the rows it shows as children.
    const fold = card.slice(card.indexOf("more={{"), card.indexOf("}}\n    >"));
    const shown = card.slice(card.indexOf("}}\n    >"));
    expect(shown).toMatch(/^\}\}\n    >\s*<Row\s+id="peer\.enabled"\s+label="Connections to people"/);
    for (const f of ['field="relay"', 'field="relay_url"', 'field="relay_port"', 'field="egress_allow"', 'field="listen_port"']) {
      expect(fold, f).toContain(f);
      expect(shown, f).not.toContain(f);
    }
    expect(PEOPLE.indexOf("<PeopleCard ")).toBeLessThan(PEOPLE.indexOf('id="peer-invite-card"'));
  });
});
