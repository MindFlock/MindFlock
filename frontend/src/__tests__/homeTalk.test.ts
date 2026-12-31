/** Home's field talks to a session (components/home/homeTalk): the field
 * and Send name it, × is Best place, it lapses after 20 quiet minutes by the
 * page's clock too; a send carries the one the field showed. And a picture
 * in the field shows as its chip only: the textarea holds the words, the
 * codes ride at the end of the value (components/home/fieldCodes). */

import { beforeEach, describe, expect, it, vi } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const { api } = vi.hoisted(() => ({ api: vi.fn() }));
vi.mock("../api/client", () => ({ api, ApiError: class extends Error {} }));

const T = await import("../components/home/homeTalk");
const C = await import("../components/home/fieldCodes");
const F = await import("../components/home/HomeField");
const { HOME_KEY } = await import("../components/home/useHome");
const { queryClient } = await import("../state/queries");
const { topBoxDraft } = await import("../lib/topBoxOpen");
const { code, codeFilesWith } = await import("./sourceText");

const NOW_S = Date.now() / 1000;
const target = (over: Partial<import("../components/home/homeTalk").Talking> = {}) => ({
  title: "harbor::api-auth",
  how: "picked",
  since: NOW_S - 60,
  lapses_at: NOW_S + 1140,
  ...over,
});
function field(t: unknown) {
  const client = new QueryClient();
  client.setQueryData(T.TARGET_KEY, { target: t });
  return renderToStaticMarkup(
    createElement(QueryClientProvider, { client }, createElement(F.HomeField as never, { agent: { enabled: true } } as never))
  );
}

beforeEach(() => {
  api.mockReset();
  topBoxDraft.save("");
  queryClient.setQueryData(HOME_KEY, { entries: [], more: false, host: { computer: "studio", this_computer: true, epoch: 1, on: true, computers: [] }, agent: { state: "asleep", line: "", enabled: true } });
});

describe("who Home's field talks to", () => {
  it("names it on the field and on Send, with × for Best place", () => {
    const html = field(target());
    expect(html).toContain('class="home-talking" role="status"');
    expect(html).toContain("Talking to <b>api-auth</b>");
    expect(html).toContain('aria-label="Best place"');
    expect(html).toContain(">Send to api-auth<");
    expect(html).toContain('<span class="home-hint-talk">Lines that name nothing go to api-auth · </span>Enter sends');
  });
  it("Best place: no chip, Send is Send", () => {
    const html = field(null);
    expect(html).not.toContain("home-talking");
    expect(html).toMatch(/>Send</);
  });
  it("lapses after 20 quiet minutes by this page's clock as well", () => {
    expect(T.stillTalking(target(), Date.now())).not.toBeNull();
    expect(T.stillTalking(target({ lapses_at: NOW_S - 1 }), Date.now())).toBeNull();
    expect(T.stillTalking(target({ title: "" }), Date.now())).toBeNull();
    expect(field(target({ lapses_at: NOW_S - 1 }))).not.toContain("home-talking");
    expect(T.talkingName({ title: "ember" })).toBe("ember");
  });
  it("× and a press on a session's line set it through Home's server", async () => {
    api.mockResolvedValueOnce({ target: null });
    await T.talkTo("");
    expect(api).toHaveBeenCalledWith("/api/home/target", { method: "POST", json: { title: "" } });
    api.mockRejectedValueOnce(new Error("no open session is called that"));
    await expect(T.talkTo("gone")).resolves.toBeUndefined();
    expect(codeFilesWith("/api/dispatch").filter((p) => p.includes("components/home/"))).toEqual([]);
  });
  it("a send carries the one the field showed, and reads it again after", () => {
    const src = code("components/home/HomeField.tsx");
    expect(src).toContain('target: mode === "auto" ? talking?.title ?? "" : undefined');
    expect(src).toMatch(/putEntry\(entry\);[\s\S]{0,200}invalidateQueries\(\{ queryKey: TARGET_KEY \}\)/);
    // The server sets it when the line lands (after its Undo grace), typed
    // or queued on a busy session: read again as each one goes.
    const talk = code("components/home/homeTalk.ts");
    expect(talk).toContain('l.state === "sent" || l.state === "queued"');
    expect(talk).toMatch(/useEffect\(\(\) => \{\s+if \(on\) void queryClient\.invalidateQueries\(\{ queryKey: TARGET_KEY \}\);\s+\}, \[on, gone\]\);/);
    const say = code("components/home/homeSay.ts");
    expect(say).toContain("...(b.target !== undefined ? { target: b.target } : {})");
  });
  it("pressing a session's name, opening it or answering it is attention", () => {
    const thread = code("components/home/HomeThread.tsx");
    expect(thread).toContain('className={"home-leg-talk" + (bold ? "" : " home-leg-place")}');
    // A full leg keeps its bold place inside the press (Send now lines up on it).
    expect(thread).toContain('{bold ? <b className="home-leg-place">{name}</b> : name}');
    expect(thread).toMatch(/function openTalking\(title: string\): void \{\s+void talkTo\(title\);\s+selectSession\(title\);/);
    expect(thread).not.toMatch(/onClick=\{\(\) => selectSession\(/);
    expect(code("components/home/homeActs.tsx")).toContain("onClickCapture={() => void talkTo(row)}");
  });
});

describe("a picture in Home's field is its chip only", () => {
  it("the words without the codes; the codes at the end of the value", () => {
    expect(C.fieldWords("fix the header file:k7m2")).toBe("fix the header");
    expect(C.fieldWords("fix the header  file:k7m2 file:p9q3")).toBe("fix the header ");
    expect(C.fieldCodes("a file:k7m2 b FILE:K7M2 file@studio:p9q3")).toEqual(["file:k7m2", "file@studio:p9q3"]);
    expect(C.fieldValue("file:k7m2 fix the header")).toBe("fix the header file:k7m2");
    expect(C.fieldValue("see hub:k7m2 here")).toBe("see here file:k7m2");
    expect(C.joinField("words", [])).toBe("words");
    // "file:line" is words, not a code.
    expect(C.fieldWords("open file:line 40")).toBe("open file:line 40");
  });
  it("the textarea shows the words; the chips read the value", () => {
    topBoxDraft.save("why is this red file:k7m2");
    const html = field(null);
    const box = /<textarea[^>]*class="home-input"[^>]*>([^<]*)<\/textarea>/.exec(html);
    expect(box?.[1]).toBe("why is this red");
    const src = code("components/home/HomeField.tsx");
    expect(src).toContain("value={fieldWords(text)}");
    expect(src).toContain("useTopBoxFiles(box, text, write)");
  });
});

describe("sends and × reach the server in the order pressed", () => {
  it("× pressed while a send is on its way goes after it, and a failed send holds nothing", async () => {
    const S = await import("../components/home/homeSay");
    const seen: string[] = [];
    let release: () => void = () => {};
    api.mockReset();
    api.mockImplementation((path: string, init: { json?: { title?: string; text?: string } }) => {
      seen.push(path + " " + (init?.json?.title ?? init?.json?.text ?? ""));
      if (path === "/api/home/say" && init?.json?.text === "slow")
        return new Promise((ok) => {
          release = () => ok({ entry: { id: "e1", legs: [] } });
        });
      if (init?.json?.text === "fails") return Promise.reject(new Error("no"));
      return Promise.resolve(path === "/api/home/say" ? { entry: { id: "e2", legs: [] } } : { target: null });
    });
    const sent = S.homeSay({ text: "slow", mode: "auto", here: null, via: "home", request_id: "r1" });
    const off = T.talkTo("");
    await Promise.resolve();
    await Promise.resolve();
    // The × waits: the send pressed first is still on its way.
    expect(seen).toEqual(["/api/home/say slow"]);
    release();
    await sent;
    await off;
    expect(seen).toEqual(["/api/home/say slow", "/api/home/target "]);
    await expect(S.homeSay({ text: "fails", mode: "auto", here: null, via: "home", request_id: "r2" })).rejects.toThrow();
    await T.talkTo("harbor::api-auth");
    expect(seen.at(-1)).toBe("/api/home/target harbor::api-auth");
  });
});
