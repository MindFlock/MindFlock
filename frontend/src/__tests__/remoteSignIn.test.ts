/** Accounts on your other computers (T-126, SPEC §13.2, OD-28): which of
 * your computers are listed, what each row offers (Add a Claude Code
 * account, or "Open <name>'s settings" on an older one), the waiting line,
 * and the card's place in Accounts & limits. No real computer: pure model. */

import { describe, expect, it } from "vitest";
import type { Device } from "../api/types";
import {
  computerLine,
  computerName,
  otherComputers,
  remoteTerminalPath,
  waitLine,
} from "../components/settings/screens/accounts/remoteSignInModel";
import { src } from "./sourceText";

const dev = (over: Partial<Device>): Device => ({
  device: "mac-mini",
  host: "mac-mini",
  connected: true,
  reachable: true,
  member: true,
  same_fleet: true,
  remote_login: true,
  ...over,
});

describe("accounts on your other computers", () => {
  it("lists only your own computers", () => {
    const rows = otherComputers([
      dev({}),
      dev({ device: "rig", member: false }), // paired by token, not yours
      dev({ device: "peer-box", same_fleet: false }), // another group
    ]);
    expect(rows.map((d) => d.device)).toEqual(["mac-mini"]);
  });

  it("offers Add on a computer that can take a sign-in", () => {
    expect(computerLine(dev({}))).toEqual({ kind: "add" });
  });

  it("says Open <name>'s settings on an older computer", () => {
    expect(computerLine(dev({ remote_login: false, host: "Mac mini" }))).toEqual({
      kind: "older",
      text: "Open Mac mini's settings to add an account there.",
    });
    expect(computerLine(dev({ remote_login: undefined }))).toMatchObject({ kind: "older" });
  });

  it("says so when the computer isn't connected", () => {
    expect(computerLine(dev({ reachable: false }))).toEqual({
      kind: "away",
      text: "mac-mini isn't connected right now.",
    });
  });

  it("names a computer by its host, else its key", () => {
    expect(computerName({ host: "", device: "mac-mini" })).toBe("mac-mini");
  });

  it("says it waits and that it ends by itself", () => {
    expect(waitLine("mac-mini", 900)).toBe("Waiting for you to sign in on mac-mini. It ends by itself in 15 min.");
    expect(waitLine("mac-mini", 5)).toBe("Waiting for you to sign in on mac-mini. It ends by itself in 1 min.");
  });

  it("opens the terminal of that one sign-in", () => {
    expect(remoteTerminalPath("ab12")).toBe("/api/remote-login/ab12/terminal");
  });

  it("sits in Accounts & limits and says computer, never device", () => {
    expect(src("components/settings/screens/Accounts.tsx")).toContain("<OtherComputers />");
    const ui = src("components/settings/screens/accounts/RemoteSignIn.tsx");
    expect(ui).toContain("Accounts on your other computers");
    expect(ui).toContain('agent: "claude"');
    // every sentence in it (a quoted string with a space in it) says computer
    const sentences = ui.match(/"[^"\n]* [^"\n]*"/g) || [];
    expect(sentences.length).toBeGreaterThan(3);
    for (const s of sentences) expect(s).not.toMatch(/\bdevices?\b/i);
    expect(ui).toContain("nothing is copied to");
  });
});
