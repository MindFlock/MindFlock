/** Judge 4, daily finding 3: Settings › Your computers said "Your other
 * computers: None yet" while the sidebar, the bottom bar and Move to named
 * mac-mini as yours. Every computer the app treats as yours is listed, with
 * its real state. */

import { describe, expect, it } from "vitest";
import { PAIRED_NOTE, pairedLine, pairedOnly } from "../components/settings/screens/devicesLinked";
import { linkedDevices } from "../components/bars/items/devices/devicesItemModel";
import DEVICES from "../components/settings/screens/Devices.tsx?raw";
import type { DevicesResponse } from "../api/types";

const resp: DevicesResponse = {
  self: { device: "laptop", host: "laptop" },
  devices: [
    { device: "laptop", host: "laptop", connected: true },
    { device: "mac-mini", host: "mac-mini", has_token: true, connected: true, reachable: true, sessions: 2 },
    { device: "work-pc", host: "work-pc", has_token: true, connected: false, reachable: false },
    { device: "office", host: "office", member: true, connected: true },
    { device: "stranger", host: "stranger", connected: false, reachable: true },
  ],
};

describe("Your computers lists every computer the app calls yours", () => {
  it("the paired ones not on the roster, never a stranger, never this one", () => {
    expect(pairedOnly(resp, ["laptop", "office"]).map((d) => d.device)).toEqual(["mac-mini", "work-pc"]);
    // Together with the roster, exactly the bottom bar's list.
    const shown = new Set([...pairedOnly(resp, ["laptop", "office"]).map((d) => d.device), "office"]);
    expect(shown).toEqual(new Set(linkedDevices(resp).map((d) => d.device)));
    // One already on the roster is not listed twice.
    expect(pairedOnly(resp, ["laptop", "office", "MAC-MINI"]).map((d) => d.device)).toEqual(["work-pc"]);
  });
  it("each says its real state", () => {
    const [mini, pc] = pairedOnly(resp, ["office"]);
    expect(pairedLine(mini)).toBe("Connected · 2 sessions");
    expect(pairedLine(pc)).toBe("Not connected");
    expect(pairedLine({ ...pc, error: "it didn't answer" })).toBe("Not connected: it didn't answer");
    expect(pairedLine({ ...pc, reachable: true, remote_control: false })).toBe("Remote control is off there");
  });
  it("None yet only when there is none at all", () => {
    expect(DEVICES).toMatch(/!others\.length && !paired\.length && \(\s*<Row\s+id="devices-intro"\s+label="None yet"/);
    expect(DEVICES).toMatch(/const paired = pairedOnly\(devices\.data/);
    expect(DEVICES).toContain("{PAIRED_NOTE}");
    expect(PAIRED_NOTE).toContain("settings don't sync");
  });
});
