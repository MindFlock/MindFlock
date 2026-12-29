/** An answer to a question no agent asked can be changed afterwards
 * (newcomer judge 10, finding 7): "Change this" on its row in Your answers,
 * and Z says where. Fed the record the scratch app's server wrote for a No
 * on "Can mac-mini take sessions…" (GET /api/decisions?answers=1). */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})), apiText: vi.fn(), instApi: vi.fn() }));

const { CHANGE_THIS, changeAt, changeLine } = await import("../lib/changeAt");
const { YourAnswers, parseAnswers } = await import("../components/decisions/History");
const { ANSWERS_KEY } = await import("../lib/oneList");
const { queryClient } = await import("../state/queries");
const { QueryClientProvider } = await import("@tanstack/react-query");

// What the server sent, trimmed to one answer of each sort.
const BODY = {
  answers: [
    { id: "a2", at: 1_800_000_100, card: "device_takes-4a7f58218046", ref: "", kind: "device_takes", session: "", subject: "mac-mini", asked: "Can mac-mini take sessions when this computer runs short?", said: "No, keep them here", outcome: "Nothing moves to mac-mini by itself; you can change this in Settings, Your computers", note: "", op: "no", source: "web", undone: false },
    { id: "a1", at: 1_800_000_000, card: "permission-2924380ee391", ref: "", kind: "permission", session: "billing-export", subject: "billing-export", asked: "Wants to run a command: uv add redis", said: "Sure, just this once", outcome: "", note: "", op: "yes", source: "web", undone: false },
  ],
};

function rows(): string[] {
  queryClient.setQueryData(ANSWERS_KEY, parseAnswers(BODY));
  const html = renderToStaticMarkup(createElement(QueryClientProvider, { client: queryClient }, createElement(YourAnswers, { nameOf: (t: string) => t, onOpen: () => {} })));
  return html.split('<li class="ans-row').slice(1);
}

describe("Change this on a question no agent asked", () => {
  it("the mac-mini row offers Change this; a session's row keeps Open", () => {
    const [mac, billing] = rows();
    expect(mac).toContain("mac-mini");
    expect(mac).toContain(">" + CHANGE_THIS + "</button>");
    expect(mac).toContain('title="Change it in Settings › Your computers"');
    expect(mac).not.toContain(">Open</button>");
    expect(billing).toContain(">Open</button>");
    expect(billing).not.toContain(CHANGE_THIS);
  });

  it("knows where each such answer is changed: the place its own No line names", () => {
    expect(changeAt("device_takes")).toEqual({ where: "Settings › Your computers", screen: "devices" });
    expect(changeAt("share_history")).toEqual({ where: "Settings › Connections", screen: "connections" });
    expect(changeAt("permission")).toBeNull();
    expect(changeAt("")).toBeNull();
  });

  it("Z after such an answer says where, with Change this; after any other, as before", () => {
    expect(changeLine(changeAt("device_takes")!)).toBe("To change it: Settings › Your computers");
    const view = code("components/decisions/DecisionsView.tsx");
    expect(view).toContain("lastAnswered.current = card.served?.kind || card.kind;");
    expect(view).toContain("const p = changeAt(lastAnswered.current);");
    expect(view).toContain("return void toast(changeLine(p), {");
    expect(view).toContain("return void toast(NOTHING_TO_UNDO);");
  });
});
