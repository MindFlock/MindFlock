/** People in the sidebar and the bars (components/sidebar/PeopleGroups,
 * ledger S16, S17, S20, S21, D6):
 *
 *  - the person's shared session is a row of their own group (no more
 *    "Shared with you" block at the top of the list), and a person who
 *    shares only that session gets a group of their own, under the
 *    computers;
 *  - a person's ⋯: Watch their session (greyed with the reason when there is
 *    none) and People settings…;
 *  - a computer's ⋯ is the same ui/Menu, with the same rows as 0.24's
 *    inline strip: Add to my devices… / Connect… (or Your devices… for a
 *    note with nothing to press) and Disconnect… (danger, asks first);
 *  - guest links are an item in the bottom bar, not a strip in the sidebar. */

import { describe, expect, it } from "vitest";
import type { MenuItem } from "../components/ui/Menu";
import {
  GUESTS_ITEM_ID,
  deviceMenuEntries,
  personMenuEntries,
  shareRowWords,
  sharesWithYou,
} from "../components/sidebar/PeopleGroups";
import { barItem } from "../components/bars/registry";
import { ALL_CODE, code } from "./sourceText";

const noop = () => {};
const items = (e: ReturnType<typeof deviceMenuEntries>) => e as MenuItem[];

describe("people who share with you", () => {
  const link = (o: object = {}) => ({
    link_id: "L1",
    peer_name: "Erik",
    connected: true,
    their_share: { shared: true, agent: "running" },
    ...o,
  });

  it("only a connected link with a share counts", () => {
    expect(sharesWithYou(link())).toBe(true);
    expect(sharesWithYou(link({ connected: false }))).toBe(false);
    expect(sharesWithYou(link({ their_share: { shared: false, agent: "none" } }))).toBe(false);
    expect(sharesWithYou(link({ their_share: null }))).toBe(false);
  });

  it("the share reads as a row: their name over what it is", () => {
    expect(shareRowWords(link())).toMatchObject({
      name: "Erik’s session",
      line: "Running · their screen, files and changes",
      running: true,
    });
    expect(shareRowWords(link({ their_share: { shared: true, agent: "stopped" } })).line).toMatch(/^Stopped/);
  });

  it("their ⋯: Watch their session, greyed with the reason when there is none", () => {
    const on = personMenuEntries(link()) as MenuItem[];
    expect(on.map((e) => e.label)).toEqual(["Watch their session", "People settings…"]);
    expect(on[0].disabled).toBeUndefined();
    const none = personMenuEntries(link({ their_share: { shared: false, agent: "none" } })) as MenuItem[];
    expect(none[0].disabled).toBe("they share none now");
    const off = personMenuEntries(link({ connected: false })) as MenuItem[];
    expect(off[0].disabled).toBe("not connected");
  });
});

describe("a computer's ⋯", () => {
  it("keeps 0.24's rows: Add to my devices… / Connect…, then Disconnect…", () => {
    expect(items(deviceMenuEntries({ action: "add", canDisconnect: true, onAction: noop, onDisconnect: noop })).map((e) => e.label)).toEqual([
      "Add to my computers…",
      "Disconnect…",
    ]);
    expect(items(deviceMenuEntries({ action: "connect", canDisconnect: false, onAction: noop, onDisconnect: noop })).map((e) => e.label)).toEqual([
      "Connect…",
    ]);
  });

  it("Disconnect… is the danger row (it asks first)", () => {
    const d = items(deviceMenuEntries({ canDisconnect: true, onAction: noop, onDisconnect: noop }));
    expect(d).toHaveLength(1);
    expect(d[0]).toMatchObject({ label: "Disconnect…", danger: true });
  });

  it("a note with nothing to press offers Your devices…; this computer has no ⋯", () => {
    expect(items(deviceMenuEntries({ note: "remote control is off on that computer", canDisconnect: false, onAction: noop, onDisconnect: noop })).map((e) => e.label)).toEqual(["Your computers…"]);
    expect(deviceMenuEntries({ canDisconnect: false, onAction: noop, onDisconnect: noop })).toEqual([]);
  });
});

describe("wiring", () => {
  const SIDEBAR = code("components/sidebar/Sidebar.tsx");

  it("the person's share sits in their group, and share-only people get one under the computers", () => {
    expect(SIDEBAR).toMatch(/\{!sec\.collapsed && shares\.has\(g\.link\) && <PersonShareRow link=\{shares\.get\(g\.link\)!\} \/>\}/);
    expect(SIDEBAR).toContain("<SharedPeople drawn={new Set(peers.map((g) => g.link))} />");
    // The 0.24 block is gone everywhere.
    expect(ALL_CODE).not.toContain("PeerSharedRows");
    expect(ALL_CODE).not.toContain('id="peer-shared-rows"');
  });

  it("group labels open the one ui/Menu, never an inline strip", () => {
    const GROUPS = code("components/sidebar/DeviceGroups.tsx");
    expect(GROUPS).toMatch(/<GroupMenu\s+label=\{props\.label\}\s+entries=\{entries\}/);
    for (const src of [SIDEBAR, GROUPS]) {
      expect(src).not.toContain('role="menu"');
      expect(src).not.toContain("device-menu");
    }
    const PEOPLE = code("components/sidebar/PeopleGroups.tsx");
    expect(PEOPLE).toMatch(/\{m\.open && <Menu \{\.\.\.m\.menuProps\} label=\{props\.label\}/);
  });

  it("guest links are a bottom bar item, not a sidebar strip", () => {
    const spec = barItem(GUESTS_ITEM_ID);
    expect(spec?.bar).toBe("bottom");
    expect(spec?.zone).toBe("right");
    // Always drawn when there is something open: not a switch to turn off.
    expect(spec?.optional).toBeFalsy();
    expect(ALL_CODE).not.toContain('id="guest-bar"');
  });
});
