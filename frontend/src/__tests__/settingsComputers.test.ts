/** Settings › Your computers, Your phone and People on cards (SPEC §9.3,
 * T-069).
 *
 * Pinned here:
 *  - Your computers opens on This computer and the roster, never on the
 *    Tailscale plumbing: that, the far-away switch, the shared link and Add
 *    over SSH are drill-ins of their own, as are Settings sync and Update
 *    rollout; the "When this computer runs short" slot (T-110) follows;
 *  - Add a computer sits on the roster card's head;
 *  - Your phone leads with the phone's browser (the iPhone app only once
 *    one has paired from it), then the QR with its one sentence; the phone
 *    is made reachable right there; phones sign out here;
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

describe("Your phone leads with the phone, then the QR (SPEC §9.3)", () => {
  async function render() {
    const { Mobile } = await import("../components/settings/screens/Mobile");
    const { SettingsCtx } = await import("../components/settings/useSettings");
    const g = globalThis as Record<string, unknown>;
    g.window ??= {};
    return renderToStaticMarkup(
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
  }

  it("the phone card first (the app once it is out); the pairing card says the one sentence", async () => {
    const { SCAN_LINE, SCAN_LINE_BROWSER, IPHONE_APP_URL } = await import("../components/settings/screens/Mobile");
    expect(SCAN_LINE).toBe("Scan this with your iPhone's camera or in the MindFlock app.");
    expect(SCAN_LINE_BROWSER).toBe("Scan this with your phone's camera. MindFlock opens in the phone's browser.");
    const html = await render();
    const cards = [...html.matchAll(/<section id="([^"]+)" class="ui-card-wrap"/g)].map((m) => m[1]);
    // The phone card, then the steps in the order you do them, then
    // MindFlock's code as step 4 (newcomer judge 5, finding 1).
    expect(cards.slice(0, 3)).toEqual(["mobile-get-app", "mobile-steps", "mobile-pair"]);
    // No App Store address exists yet (TestFlight first, OD-72): the card
    // offers the phone's browser, with no button to a page that isn't there
    // and no "Get MindFlock for iPhone" heading that offers nothing
    // (newcomer judge 3, line 16).
    if (!IPHONE_APP_URL) {
      expect(html).toContain("Open MindFlock in your phone&#x27;s browser");
      // Before MindFlock's code is on the screen nothing says to scan.
      expect(html).toContain("Do steps 1 to 3 below. Then MindFlock&#x27;s code shows in step 4.");
      expect(html).not.toContain("Get MindFlock for iPhone");
      expect(html).not.toContain(">App Store<");
    } else {
      expect(html).toContain("Get MindFlock for iPhone");
      expect(html).toContain("Or open this page in any phone&#x27;s browser");
      expect(html).toContain(">App Store<");
    }
    expect(code("components/settings/screens/Mobile.tsx")).toMatch(/IPHONE_APP_URL\s*\? "Or open this page in any phone's browser"/);
  });

  it("Tailscale first, numbered steps, and no 'scan' until MindFlock's code shows (newcomer judge 5, finding 1)", async () => {
    const w = await import("../components/settings/screens/phoneWords");
    const html = await render();
    // The one sentence comes before anything else on the page.
    expect(html.indexOf(w.NEEDS_TAILSCALE)).toBeGreaterThan(0);
    expect(html.indexOf(w.NEEDS_TAILSCALE)).toBeLessThan(html.indexOf('id="mobile-steps"'));
    expect(w.NEEDS_TAILSCALE).toBe("Your phone needs Tailscale, a free app, signed in to the same account as this computer.");
    // Steps 1 to 4, in that order on the page.
    const at = [w.STEP_COMPUTER, w.STEP_PHONE, w.STEP_REACH, w.STEP_SCAN].map((t) => html.indexOf(t.replace("'", "&#x27;")));
    expect(at.every((i) => i > 0)).toBe(true);
    expect([...at].sort((a, b) => a - b)).toEqual(at);
    expect(w.STEP_COMPUTER.startsWith("1. Tailscale")).toBe(true);
    // No MindFlock code yet: no line tells you to scan one.
    expect(html).not.toMatch(/Scan the code below|Scan MindFlock&#x27;s code in|Scan this/);
    expect(html).toContain(w.SCAN_WAITING.replace("'", "&#x27;"));
    expect(w.openLine(true, false)).toBe("Scan MindFlock's code in step 4 with the phone's camera");
    expect(w.openLine(false, true)).not.toMatch(/scan/i);
    // The scan line under the QR only with the QR.
    expect(code("components/settings/screens/Mobile.tsx")).toMatch(/\{qrShown && \(\s*<p id="mobile-scan-line">/);
  });

  it("the Tailscale box under step 1 says its title once", async () => {
    const { TailscaleCardView } = await import("../components/settings/screens/TailscaleCard");
    const h = { installed: true, running: false, issues: [] } as never;
    const plain = renderToStaticMarkup(createElement(TailscaleCardView, { health: h }));
    const under = renderToStaticMarkup(createElement(TailscaleCardView, { health: h, untitled: true }));
    expect(plain).toContain("Tailscale on this computer");
    expect(under).not.toContain("Tailscale on this computer");
    const src = code("components/settings/screens/Mobile.tsx");
    expect(src.match(/<TailscaleCard /g)?.length).toBe(2);
    expect(src.match(/<TailscaleCard active=\{p\.active\} untitled /g)?.length).toBe(2);
  });

  it("with no iPhone paired, nothing on the page speaks of the app (newcomer judge 4, blocker 2)", async () => {
    const html = await render();
    for (const word of ["MindFlock app", "iPhone app", "Notifications to the app", "No iPhone paired", "the app is not out"])
      expect(html, word).not.toContain(word);
    expect(html).not.toContain('id="phone-push"');
    // The notifications card is drawn only once an iPhone has paired from the app.
    expect(code("components/settings/screens/Mobile.tsx")).toMatch(/\{iphone && <PhonePush active=\{p\.active\} \/>\}/);
  });

  it("an iPhone paired from the app brings the app's sentence back; a browser phone does not", async () => {
    const { hasIphone, scanLine, SCAN_LINE, SCAN_LINE_BROWSER } = await import("../components/settings/screens/phoneWords");
    expect(hasIphone(null)).toBe(false);
    expect(hasIphone([])).toBe(false);
    expect(hasIphone([{ kind: "browser" }, {}])).toBe(false);
    expect(hasIphone([{ kind: "browser" }, { kind: "app" }])).toBe(true);
    expect(scanLine(true)).toBe(SCAN_LINE);
    expect(scanLine(false)).toBe(SCAN_LINE_BROWSER);
    expect(SCAN_LINE_BROWSER).not.toMatch(/app\b/i);
  });

  it("the phone is made reachable on this page, in plain words, never by a jump to Your computers", async () => {
    const src = code("components/settings/screens/Mobile.tsx");
    expect(src).not.toMatch(/gotoScreen\("devices"\)/);
    expect(src).toMatch(/id="mobile-reach"[\s\S]{0,120}\{REACH_BUTTON\}/);
    expect(src).toMatch(/<Confirm\s+id="mobile-reach-confirm"[\s\S]{0,400}onConfirm=\{letReach\}/);
    expect(src).toMatch(/reach\.apply\(\{ reach: true \}\)/);
    const w = await import("../components/settings/screens/phoneWords");
    expect(w.REACH_BUTTON).toBe("Let your phone reach this computer");
    // the confirm says what pressing it does
    expect(src).toMatch(/: REACH_VERB\}/);
    expect(w.REACH_TEXT).toMatch(/restarts once/);
    for (const text of [w.REACH_BUTTON, w.REACH_TITLE, w.REACH_TEXT, w.REACH_VERB, w.REACH_LABEL, w.REACH_NOT_YET, w.REACH_OK, w.SCAN_LINE_BROWSER])
      expect(text).not.toMatch(/tailnet|127\.0\.0\.1|localhost/i);
    const html = await render();
    expect(html).not.toMatch(/tailnet|127\.0\.0\.1/i);
  });

  it("text that names a page quotes Settings' own name for it", async () => {
    const { SECURITY_PAGE } = await import("../components/settings/screens/phoneWords");
    expect(NAV).toContain('label: "' + SECURITY_PAGE.replace("Settings › ", "") + '"');
    const pairing = code("components/settings/screens/PhonePairing.tsx");
    expect(pairing).not.toContain("Settings → Security");
    expect(pairing).toContain("SECURITY_PAGE");
  });

  it("Your computers' box quotes the far-away fold by its real name", async () => {
    const { FAR_SUMMARY } = await import("../lib/fleet");
    expect(DEVICES).toMatch(/summary: FAR_SUMMARY,/);
    expect(DEVICES).toContain("open “{FAR_SUMMARY}” below");
    expect(DEVICES).not.toContain("It isn't on my network");
    expect(FAR_SUMMARY).toBe("A computer that isn't on this network");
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
