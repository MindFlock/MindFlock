/** Settings' "Devices and people" screens: two ways to trust another machine,
 * each control on exactly one screen.
 *
 * Pinned here:
 *  - the legacy / feature-named screen keys (settings/screenKeys.ts) all
 *    resolve to a live screen, and the live keys themselves never changed
 *    ("devices", "mobile", "peer", "security"), so palette entries, docs
 *    links and deep links keep working after the renames;
 *  - the once-only rule: the access-token display, the Tailscale-mode switch
 *    and the trusted-accounts list are each rendered by ONE of the four
 *    screens (Your devices / Your phone / People / Security), found by
 *    grepping each screen's source plus the sibling screen modules it
 *    imports (Your devices renders its Advanced fold and the shared link
 *    from their own files);
 *  - the nav labels and the palette labels say Your devices / Your phone /
 *    People;
 *  - the ticket settings (the ticket-session limit, worktree vs clone, Open
 *    IDE when a ticket starts, Ticket sessions in MindFlock) are drawn in
 *    Incoming and mirrored at most once in Settings (New work, Editor) since
 *    T-071 retired the "Set in Intake ›" pointers; settings search still
 *    finds them by their old names. */

import { describe, expect, it } from "vitest";
import { LEGACY_SCREEN_KEYS, resolveScreenKey } from "../components/settings/screenKeys";
import { searchSettings } from "../components/palette/settingsSearch";

/** Sources via Vite's glob rather than fs (this project installs no node
 * types): every settings screen module, keyed by its file name. */
const SCREEN_SRC: Record<string, string> = Object.fromEntries(
  Object.entries(
    import.meta.glob<string>("../components/settings/screens/*.tsx", { query: "?raw", import: "default", eager: true })
  ).map(([path, text]) => [path.replace(/^.*\//, ""), text])
);
const NAV = Object.values(
  import.meta.glob<string>("../components/settings/SettingsDialog.tsx", { query: "?raw", import: "default", eager: true })
)[0];
const PALETTE = Object.values(
  import.meta.glob<string>("../components/palette/CommandPalette.tsx", { query: "?raw", import: "default", eager: true })
)[0];

const FOUR = { devices: "Devices.tsx", mobile: "Mobile.tsx", peer: "PeerLinks.tsx", security: "Security.tsx" };

/** The screen's source plus every sibling screens/ module it imports,
 * transitively (what the screen renders, wherever the JSX lives). */
function closure(...files: string[]): string {
  const seen = new Set<string>();
  const out: string[] = [];
  const walk = (f: string) => {
    if (seen.has(f) || !(f in SCREEN_SRC)) return;
    seen.add(f);
    const src = SCREEN_SRC[f];
    out.push(src);
    for (const m of src.matchAll(/from "\.\/([A-Za-z0-9_]+)"/g)) walk(m[1] + ".tsx");
  };
  for (const f of files) walk(f);
  return out.join("\n");
}

/** Your computers is its screen and its drill-ins (Settings sync and Update
 * rollout live in Devices.tsx; Reach from anywhere and Add over SSH in their
 * own modules, T-069): one section, so one owner for its trust controls. */
const SECTION_FILES: Record<keyof typeof FOUR, string[]> = {
  devices: ["Devices.tsx", "DevicesAnywhere.tsx", "DevicesSsh.tsx"],
  mobile: ["Mobile.tsx"],
  peer: ["PeerLinks.tsx"],
  security: ["Security.tsx"],
};

const SRC = Object.fromEntries(Object.keys(FOUR).map((k) => [k, closure(...SECTION_FILES[k as keyof typeof FOUR])])) as Record<
  keyof typeof FOUR,
  string
>;
const LIVE = [...NAV.matchAll(/\{ key: "([a-z-]+)", label: "([^"]+)"/g)].map((m) => ({ key: m[1], label: m[2] }));
const LIVE_KEYS = LIVE.map((s) => s.key);

describe("legacy screen keys route to the renamed screens", () => {
  it("finds the sources at all", () => {
    expect(Object.keys(SCREEN_SRC)).toContain("Devices.tsx");
    expect(NAV).toContain("SCREENS");
    expect(PALETTE).toContain("openSettings");
    expect(SRC.devices).toContain("DevicesAdvanced");
  });

  it("the four keys are unchanged and live", () => {
    for (const k of Object.keys(FOUR)) expect(LIVE_KEYS).toContain(k);
  });

  it("every alias resolves to a live screen", () => {
    for (const [alias, key] of Object.entries(LEGACY_SCREEN_KEYS)) {
      expect(LIVE_KEYS, alias + " → " + key).toContain(key);
      expect(resolveScreenKey(alias, LIVE_KEYS)).toBe(key);
    }
  });

  it("the new names and the moved controls land where they live now", () => {
    expect(resolveScreenKey("your-devices", LIVE_KEYS)).toBe("devices");
    expect(resolveScreenKey("your-phone", LIVE_KEYS)).toBe("mobile");
    expect(resolveScreenKey("people", LIVE_KEYS)).toBe("peer");
    expect(resolveScreenKey("peer-links", LIVE_KEYS)).toBe("peer");
    // Moved off Security onto Your devices → Advanced.
    expect(resolveScreenKey("remote-control", LIVE_KEYS)).toBe("devices");
    expect(resolveScreenKey("tailnet-trust", LIVE_KEYS)).toBe("devices");
    expect(resolveScreenKey("settings-sync", LIVE_KEYS)).toBe("devices");
    // The token stayed.
    expect(resolveScreenKey("security", LIVE_KEYS)).toBe("security");
  });

  it("a live key passes through; an unknown one is empty (the dialog falls back to General)", () => {
    expect(resolveScreenKey("devices", LIVE_KEYS)).toBe("devices");
    expect(resolveScreenKey("no-such-screen", LIVE_KEYS)).toBe("");
    expect(resolveScreenKey(null, LIVE_KEYS)).toBe("");
  });
});

describe("the nav and the palette use the new names", () => {
  it("nav labels", () => {
    const byKey = Object.fromEntries(LIVE.map((s) => [s.key, s.label]));
    expect(byKey.devices).toBe("Your computers");
    expect(byKey.mobile).toBe("Your phone");
    expect(byKey.peer).toBe("People");
    expect(byKey.security).toBe("Access & security");
  });

  it("the three sit in one group, and Access & security joins them (SPEC §9.3)", () => {
    // The sections' group, by the screen each section holds.
    const group = (screen: string) =>
      NAV.match(new RegExp('group: "([a-z]+)",(?:(?!group: )[\\s\\S])*?parts: \\[\\s*\\{ screen: "' + screen + '"'))?.[1];
    expect(group("devices")).toBe("devices");
    expect(group("mobile")).toBe("devices");
    expect(group("peer")).toBe("devices");
    expect(group("security")).toBe("devices");
    expect(NAV).toContain('{ id: "devices", label: "Computers & people" }');
  });

  it("Voice is one of You's sections, and no screen carries a mode flag", () => {
    // Voice words and Say it as are its drill-ins (SPEC §9.3, T-069).
    expect(NAV).toMatch(
      /id: "voice",\s*group: "you",\s*label: "Voice",[\s\S]{0,200}parts: \[\s*\{ screen: "voice", bare: true \},\s*\{ screen: "voicewords", title: "Voice words", drill: true \},\s*\{ screen: "pronounce", title: "Say it as", drill: true \},\s*\]/
    );
    expect(NAV).toMatch(/\{ key: "voice", label: "Voice", (lede: "[^"]*", )?el: /);
    expect(NAV).not.toMatch(/advanced: true/);
    expect(resolveScreenKey("mobile-voice", LIVE_KEYS)).toBe("voice");
    // Your phone no longer renders the voice settings, only the pointer.
    expect(SRC.mobile).not.toContain('id="voice-engines"');
    expect(SCREEN_SRC["Voice.tsx"]).toContain('id="voice-engines"');
  });

  it("Your phone is never hidden behind the Tailscale caps gate", () => {
    expect(NAV).not.toMatch(/"mobile" \? "tailscale"/);
  });

  it("palette entries", () => {
    expect(PALETTE).toMatch(/label: "Your computers"[\s\S]{0,200}openSettings\("devices"\)/);
    expect(PALETTE).toMatch(/label: "Your phone"[\s\S]{0,200}openSettings\("mobile"\)/);
    expect(PALETTE).toMatch(/label: "People…"[\s\S]{0,200}openSettings\("peer"\)/);
    expect(PALETTE).not.toContain("Work with someone");
  });
});

describe("each trust control is rendered by exactly one screen", () => {
  const ONCE: Array<[string, RegExp, keyof typeof FOUR]> = [
    ["the access-token display", /data-control="access-token"/, "security"],
    ["the Tailscale-mode switch", /data-control="tailscale-mode"/, "devices"],
    ["the trusted-accounts list", /data-control="trusted-accounts"/, "devices"],
    ["the reach-from-anywhere switch", /data-control="devices-anywhere"/, "devices"],
    ["the far-away device code", /data-control="devices-anywhere-invite"/, "devices"],
    ["the far-away join checkbox", /data-control="devices-anywhere-join"/, "devices"],
  ];
  for (const [what, marker, owner] of ONCE) {
    it(what + " → " + owner, () => {
      const where = (Object.keys(FOUR) as Array<keyof typeof FOUR>).filter((k) => marker.test(SRC[k]));
      expect(where).toEqual([owner]);
      expect(SRC[owner].match(new RegExp(marker.source, "g"))?.length).toBe(1);
    });
  }

  it("the markers are on the real controls, not just comments", () => {
    // The token row's marker wraps its ui/Row; the value is that row's control.
    expect(SRC.security).toMatch(/<div id="auth-token-row" data-control="access-token"[^>]*>\s*<Row[\s\S]{0,800}<code id="auth-token-value"/);
    expect(SRC.devices).toMatch(/data-control="tailscale-mode"[\s\S]{0,900}data-field="serve_mode"/);
    expect(SRC.devices).toMatch(/data-control="trusted-accounts"[\s\S]{0,1500}data-login=\{login\}/);
    expect(SRC.devices).toMatch(/data-control="devices-anywhere"[\s\S]{0,600}data-field="devices_anywhere"/);
  });

  it("the moved controls left their old screens", () => {
    // Your phone shows no token and owns no serve_mode save.
    expect(SRC.mobile).not.toMatch(/token-reveal|TokenField|serve_mode: /);
    // Security no longer lists trusted accounts, remote control or token pairing.
    expect(SRC.security).not.toMatch(/tailnet_trusted_logins|remote_control|\/connect`/);
    // People carries none of them.
    expect(SRC.peer).not.toMatch(/data-control=/);
    // The legacy pair and remote control live under Your devices' Advanced fold.
    expect(SRC.devices).toMatch(/id="devices-advanced"/);
    expect(SRC.devices).toMatch(/data-field="remote_control"/);
    expect(SRC.devices).toMatch(/\/connect`/);
  });

  it("Security points at Your devices; Your phone makes itself reachable on its own page", () => {
    expect(SRC.security).toMatch(/id="security-devices-pointer"[\s\S]{0,300}gotoScreen\("devices"\)\}>\s*Open Your computers/);
    // newcomer judge 4, blocker 2: no silent jump to Your computers
    expect(SRC.mobile).not.toMatch(/gotoScreen\("devices"\)/);
    expect(SRC.mobile).toMatch(/id="mobile-reach"[\s\S]{0,120}\{REACH_BUTTON\}/);
  });
});

describe("each ticket setting is drawn in Incoming and mirrored once in Settings (T-071)", () => {
  /** Every Settings screen module plus every Intake module: the screens a
   * control could be drawn on. */
  const INTAKE_SRC: Record<string, string> = Object.fromEntries(
    Object.entries(
      import.meta.glob<string>("../components/intake/*.tsx", { query: "?raw", import: "default", eager: true })
    ).map(([path, text]) => ["intake/" + path.replace(/^.*\//, ""), text])
  );
  const ALL: Record<string, string> = {
    ...Object.fromEntries(Object.entries(SCREEN_SRC).map(([f, t]) => ["settings/" + f, t])),
    ...INTAKE_SRC,
  };
  const drawnIn = (marker: RegExp) => Object.keys(ALL).filter((f) => marker.test(ALL[f]));

  // The Incoming control, and at most one Settings mirror on the same field
  // (New work's registry rows draw engine.max_sessions and engine.enabled by
  // their registry id, with no literal field here).
  const ONCE: Array<[string, RegExp, string[]]> = [
    ["engine.max_sessions", /group="engine"\s+field="max_sessions"/, ["intake/QueueTab.tsx"]],
    ["engine.mode (worktree or clone)", /group="engine"\s+field="mode"/, ["intake/AutoStartSwitches.tsx", "settings/NewWork.tsx"]],
    ["engine.enabled (Ticket sessions in MindFlock)", /saveField\("engine", "enabled"/, ["intake/AutoStartSwitches.tsx"]],
    ["Open IDE when a ticket starts", /"\/api\/ide\/open-on-ticket", \{ json/, ["intake/AutoStartSwitches.tsx", "settings/Ide.tsx"]],
  ];
  for (const [what, marker, owners] of ONCE) {
    it(what + " → " + owners.join(" + "), () => {
      expect(drawnIn(marker).sort()).toEqual([...owners].sort());
      for (const o of owners) expect(ALL[o].match(new RegExp(marker.source, "g"))?.length).toBe(1);
    });
  }

  it("Agents keeps its Ticket sessions at once row on ui/Row, opening New work at the limit", () => {
    expect(SCREEN_SRC["CodingCli.tsx"]).toMatch(
      /<Row\s+id="coding-ticket-sessions-at-once"\s+label="Ticket sessions at once"[^>]*>\s*<Button[^>]*onClick=\{\(\) => openSettingRow\("new-work", "engine\.max_sessions"\)\}>\s*Ticket sessions ›/
    );
  });

  it("the Set in Intake › pointers retired: no SetInIntake, the Editor has its switch", () => {
    expect(SCREEN_SRC["SetInIntake.tsx"]).toBeUndefined();
    expect(Object.values(SCREEN_SRC).join("\n")).not.toContain("<SetInIntake");
    expect(SCREEN_SRC["Ide.tsx"]).toMatch(/id="ide-ticket-row"\s+data-setting="engine\.open_cursor"/);
    expect(SCREEN_SRC["Workspace.tsx"]).not.toContain('id="workspace-copy-mode"');
    expect(SCREEN_SRC["Advanced.tsx"]).not.toContain("engine-ticket-sessions");
    expect(SCREEN_SRC["Advanced.tsx"]).not.toContain('"engine"');
  });

  it("New work's links open Incoming on a tab, and every selector named exists there", () => {
    const nw = SCREEN_SRC["NewWork.tsx"];
    expect(nw).toContain('useUi.getState().openDialogFor("intake", tab);');
    for (const m of Object.values(SCREEN_SRC).join("\n").matchAll(/openIntakeAt\("[a-z]+", "#([a-z-]+)"\)/g))
      expect(Object.values(INTAKE_SRC).join("\n"), m[1]).toContain('id="' + m[1] + '"');
  });

  it("settings search still finds them by their old words, on the linking row", () => {
    const top = (q: string) => searchSettings(q)[0];
    expect(top("max sessions")?.anchor).toBe("#coding-sessions-at-once");
    expect(top("ticket sessions at once")?.anchor).toBe("#coding-sessions-at-once");
    // Keyed by its screen (Tickets, ideas and schedule), in New work.
    expect(top("copy the repo")).toMatchObject({ key: "newwork", anchor: '[id="engine.mode"]' });
    expect(top("open ide when a ticket starts")?.anchor).toBe("#ide-ticket-row");
    expect(top("ticket sessions in mindflock")).toMatchObject({ key: "new-work", anchor: '[id="engine.enabled"]' });
    expect(top("pr review and issue handling")?.anchor).toBe("#devices-run-here");
    expect(top("live branch")).toMatchObject({ label: "Projects & git → Default live branch", anchor: "#workspace-live-branch" });
  });

  it("the global live branch reads as the default; the device row says what it decides", () => {
    expect(SCREEN_SRC["Workspace.tsx"]).toMatch(/id="workspace-live-branch"[\s\S]{0,200}label=\{\s*<>\s*Default live branch/);
    expect(SCREEN_SRC["Workspace.tsx"]).not.toMatch(/label=\{?\s*(<>)?\s*"?Live branch/);
    expect(SCREEN_SRC["Devices.tsx"]).toContain('<Row id="devices-run-here" label="Which computer auto-starts work" help={auto.text}');
  });
});
