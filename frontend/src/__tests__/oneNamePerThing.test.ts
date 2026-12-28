/** Judge 2 N9: one thing, one name. Incoming is Incoming in Settings and on
 * Health; a "Connections" link lands on a card called Connections; the
 * bell, the toasts and the OS notifications say a session's name without its
 * rail slot ("[5]", shown nowhere else); "halted" is gone; the Canvas drawer
 * and the route picker's switch and heads have plain names. */
import { describe, expect, it } from "vitest";
import { code } from "./sourceText";
import { SECTIONS } from "../components/settings/SettingsDialog";
import { DRAWER_NAME } from "../components/flights/SkyDrawer";
import { HALT_POINT_LINE } from "../components/flights/SkyChain";
import { shipLine } from "../lib/agentMessages";
import { EVENT_GROUP_HINT } from "../lib/flights";

describe("one name per thing", () => {
  it("Settings calls the section Incoming, and Health's link opens Incoming", () => {
    expect(SECTIONS.find((s) => s.id === "new-work")?.label).toBe("Incoming");
    expect(code("components/palette/settingsSearch.ts")).toContain('label: "Incoming → Sources"');
    expect(code("components/palette/settingsSearch.ts")).not.toContain('label: "New work');
  });

  it("the card a Connections link lands on is called Connections", () => {
    const page = SECTIONS.find((s) => s.id === "connections");
    expect(page?.label).toBe("Connections");
    expect(page && "parts" in page ? page.parts?.[0] : null).toMatchObject({ screen: "connections" });
    expect(code("components/settings/screens/Connections.tsx")).toContain('title="Connections"');
  });

  it("no notification leads with the rail slot", () => {
    for (const f of ["components/NotificationsBell.tsx", "components/EventToasts.tsx", "lib/desktopNotify.ts"]) {
      const src = code(f);
      expect(src, f).not.toContain("slotNumber");
      expect(src, f).not.toContain('"[" + ');
    }
  });

  it("halted is gone: the toast, the lead's line and the Settings switch say failed", () => {
    expect(code("lib/toastLook.ts")).toContain('return "Shipping failed on " + name');
    expect(code("components/EventToasts.tsx")).toContain("shipFailedToast(namedSlot(env.session),");
    expect(code("components/EventToasts.tsx")).not.toMatch(/"[^"]*\bhalted\b[^"]*"\s*\+/);
    expect(code("components/settings/screens/Workspace.tsx")).toContain("Tell the agent when shipping fails");
    expect(code("components/settings/screens/Workspace.tsx")).not.toContain("shipping halt");
    const row = {
      title: "a",
      status: "running",
      activity: "idle",
      stage: "agent",
      lane: { target: "pr", ask_first: false },
      autopilot: { depth: "pr", state: "halted", step: "", reason: "no origin remote", source: "run", item: "" },
    } as unknown as Parameters<typeof shipLine>[0];
    const line = shipLine(row);
    expect(line?.lead).toBe("! shipping failed");
    expect(line?.title.startsWith("Shipping failed: no origin remote.")).toBe(true);
  });

  it("the Canvas drawer, the route editor's switch and the route list's heads have plain names", () => {
    expect(DRAWER_NAME).toBe("Not running");
    expect(HALT_POINT_LINE).toBe("Paused here, as you asked");
    const editor = code("components/routes/RouteEditor.tsx");
    expect(editor).toContain('<Switch label="Show in New"');
    expect(editor).not.toContain("In the picker");
    const list = code("components/routes/RouteList.tsx");
    expect(list).toContain('<h2 className="re-group">Built-in routes</h2>');
    expect(list).toContain("/> Shown in New");
    expect(list).not.toContain(">More</h2>");
    // The hint under By hand says which option it describes.
    expect(EVENT_GROUP_HINT.startsWith("When something happens: ")).toBe(true);
  });
});
