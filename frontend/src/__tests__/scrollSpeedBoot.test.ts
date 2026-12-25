import { describe, expect, it } from "vitest";
import APP_SRC from "../App.tsx?raw";
import GENERAL_SRC from "../components/settings/screens/General.tsx?raw";
import APPEARANCE_SRC from "../components/settings/screens/Appearance.tsx?raw";

describe("terminal scroll speed survives a reload and a restart", () => {
  it("the app applies the stored wheel speed at boot, not only when General mounts", () => {
    expect(APP_SRC).toContain('api<{ speed?: number }>("/api/scroll-speed")');
    expect(APP_SRC).toContain("setWheelDamping(s.speed)");
    expect(APP_SRC).toContain('import { setWheelDamping } from "./lib/terminals"');
  });

  it("the scroll speed is Appearance › Terminal's; the budgets left General for Accounts & limits (T-061)", () => {
    const terminal = APPEARANCE_SRC.indexOf('<Card title="Terminal">');
    expect(terminal).toBeGreaterThan(-1);
    expect(APPEARANCE_SRC.indexOf("<ScrollSpeedRow />")).toBeGreaterThan(terminal);
    expect(GENERAL_SRC).not.toContain("ScrollSpeedRow");
    expect(GENERAL_SRC).not.toContain("session_budget_usd");
    expect(GENERAL_SRC).not.toContain("AdvancedFold");
  });
});
