/** Notifications land on the card (T-037, SPEC §6.6).
 *
 * Every door about something that waits on you opens Needs you AT that
 * card — the OS notification of a session asking (`decisions:<title>`), the
 * in-app toasts for an ask or an agent that closed, and voice "what needs
 * me" (the server names the session it read first) — never the session, and
 * never the ask pop-up. One door: lib/desktopNotify `openNeedsYouAt`. */

import { describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";
import { code } from "./sourceText";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});
vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})), instApi: vi.fn(async () => ({})), ApiError: class extends Error {} }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { openNeedsYouAt, openNotifyTarget, desktopNoteFor, DECISIONS_TARGET } = await import("../lib/desktopNotify");
const { useUi } = await import("../state/store");
const { decisionCards, cardFor } = await import("../lib/decisions");

const NOW = Math.floor(Date.now() / 1000);
const asks = (title: string, since: number) =>
  ({
    title,
    program: "claude",
    provider: "claude",
    status: "running",
    started: true,
    stage: "agent",
    activity: "clarify",
    activity_since: since,
    diff_stat: null,
    workspace_missing: false,
    last_turn: null,
    asking: { kind: "question", text: "Keep two decimals?", ts: since, dialog_id: null, parsed: false, source: null },
  }) as unknown as Instance;

describe("the door", () => {
  it("opens Needs you on the card a title names, with no pop-up over it", () => {
    useUi.setState({ view: "grid", openDialog: "ask", dialogTarget: "csv-export" } as never);
    openNeedsYouAt("csv-export");
    const ui = useUi.getState();
    expect(ui.view).toBe("decisions");
    expect(ui.deckStart).toMatchObject({ target: "csv-export" });
    expect(ui.openDialog).toBeNull();
  });

  it("an OS notification for csv-export asking carries that door, and its click takes it", () => {
    const n = desktopNoteFor("session.question", { text: "Keep two decimals?" }, { session: "csv-export" });
    expect(n?.target).toBe(DECISIONS_TARGET + "csv-export");
    useUi.setState({ view: "grid" } as never);
    openNotifyTarget(n!.target);
    expect(useUi.getState().deckStart).toMatchObject({ target: "csv-export" });
  });

  it("the stack starts on csv-export's card, not on the oldest one", () => {
    // billing-export asked first: a plain door would open on it.
    const cards = decisionCards({ instances: [asks("billing-export", NOW - 600), asks("csv-export", NOW - 60)] });
    expect(cards.length).toBe(2);
    expect(cardFor(cards, "csv-export")?.title).toBe("csv-export");
    // A card drawn from the server's own is keyed `card:<id>`; a link has the id.
    const two = { ...cards[0], key: "card:overlap:a|b", title: "" };
    expect(cardFor([...cards, two], "overlap:a|b")).toBe(two);
  });
});

describe("every surface uses it", () => {
  it("the toasts for an ask and for an agent that closed", () => {
    const t = code("components/EventToasts.tsx");
    expect(t).toMatch(/function openCardFromToast\(title: string\) \{\s*openNeedsYouAt\(title\);\s*\}/);
    expect(t.match(/onClick: \(\) => openCardFromToast\(env\.session\)/g)).toHaveLength(3);
  });

  it("voice 'what needs me': said, then Needs you on the card it read first", () => {
    const m = code("components/TopBarMic.tsx");
    expect(m).toMatch(/case "needs":\s*announce\(r\.say \|\| ""\);\s*if \(r\.title\) openNeedsYouAt\(r\.title\);\s*return;/);
  });
});
