/** Settings → General: saved scrollback and keep-awake (backend
 * core/scrollback_store.py, core/keep_awake.py). */

import { describe, expect, it } from "vitest";
import type { KeepAwakeStatus } from "../api/types";
import { code } from "./sourceText";

const {
  KEEP_AWAKE_LABEL,
  KEEP_AWAKE_OPTIONS,
  SCROLLBACK_LABEL,
  keepAwakeLine,
} = await import("../components/settings/screens/General");

const base: KeepAwakeStatus = {
  mode: "auto",
  platform: "linux",
  holding: false,
  since: null,
  last_working: null,
  settle_s: 90,
  supported: true,
  note: "",
};

describe("keep-awake row", () => {
  it("offers off / auto / on with off as the empty value", () => {
    expect(KEEP_AWAKE_LABEL).toBe("Keep this computer awake while agents work");
    expect(KEEP_AWAKE_OPTIONS.map((o) => o.value)).toEqual(["", "auto", "on"]);
  });

  it("says plainly when this computer can't hold a lock (WSL)", () => {
    const note = "This server runs inside WSL: the Windows host decides when the machine sleeps";
    expect(keepAwakeLine({ ...base, platform: "wsl", supported: false, note })).toBe(note);
  });

  it("says whether it holds the lock now", () => {
    expect(keepAwakeLine({ ...base, holding: true })).toBe("Holding the computer awake now.");
    expect(keepAwakeLine(base)).toBe("Not holding: no agent is working.");
    expect(keepAwakeLine({ ...base, mode: "off" })).toBe("");
    expect(keepAwakeLine(null)).toBe("");
  });

  it("a refused lock shows the server's reason", () => {
    expect(keepAwakeLine({ ...base, note: "systemd-inhibit refused: Access denied" })).toContain(
      "Access denied"
    );
  });
});

describe("saved scrollback row", () => {
  it("reads unset as on and saves general.save_scrollback", () => {
    expect(SCROLLBACK_LABEL).toBe("Keep each agent's earlier output after a restart");
    const src = code("components/settings/screens/General.tsx");
    expect(src).toContain('const stored = s.get("general", "save_scrollback");');
    expect(src).toContain('s.saveField("general", "save_scrollback", e.target.checked);');
    expect(src).toContain("<SaveScrollbackRow />");
    expect(src).toContain("<KeepAwakeRow />");
  });
});
