/** A path pasted or sent for a session on another computer (lib/pastePaths,
 * backend core/paste_paths.py). The server decides; this side marks the
 * person's requests, keeps ordinary terminal paste instant, and says
 * "Sending the file to mac-mini…" then what was done. */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Terminal } from "@xterm/xterm";
import { api } from "../api/client";
import { pasteText } from "../lib/clipboard";
import { LOOKS_RE, PERSON_HEADER, looksLikePaths, pasteNote, sendingWords } from "../lib/pastePaths";

/** The same samples the server's test reads (tests/unit/test_paste_paths.py
 * LOOKS_SAMPLES): both sides call the same strings paths. */
const PATHS = [
  "/home/me/.mindflock/hub/gw97/Screenshot 2026-12-29 093918.png",
  "look at /home/me/x.png please",
  '"/home/me/My Pictures/x.png"',
  "/home/me/My\\ Pictures/x.png",
  "~/Pictures/x.png",
  "file:///home/me/x.png",
  "C:\\Users\\me\\Pictures\\x.png",
  "\\\\wsl$\\distro\\home\\me\\x.png",
  "\\\\wsl.localhost\\distro\\home\\me\\x.png",
  "two\n/a/b.png",
];
const NOT_PATHS = ["/compact", "and/or", "https://x.com/a/b", "1 / 2", "plain words", "", "x".repeat(20000) + " /a/b"];

describe("looksLikePaths", () => {
  it("knows every path form the server does", () => {
    for (const t of PATHS) expect(looksLikePaths(t), t).toBe(true);
  });
  it("leaves slash commands, URLs, prose and long text alone", () => {
    for (const t of NOT_PATHS) expect(looksLikePaths(t), t.slice(0, 40)).toBe(false);
  });
  it("is the server's regex", () => {
    expect(LOOKS_RE.source).toBe(
      "(?:^|(?<=[\\s\"'(<[=`]))(?:~[/\\\\]|\\/[^\\s/]+\\/|[A-Za-z]:[\\\\/]|\\\\\\\\[^\\s\\\\]|file:\\/\\/)"
    );
  });
});

describe("sendingWords", () => {
  const t = encodeURIComponent("mac-mini::fix-login");
  it("names the computer for a send that may carry a file", () => {
    expect(sendingWords("/api/instances/" + t + "/send", { json: { text: "see /a/b.png" } })).toBe(
      "Sending the file to mac-mini…"
    );
    expect(sendingWords("/api/instances/" + t + "/queue", { json: { texts: ["x", "/a/b.png"] } })).toBe(
      "Sending the file to mac-mini…"
    );
    expect(sendingWords("/api/devices/mac-mini/fwd/api/instances", { json: { prompt: "~/x/y.png" } })).toBe(
      "Sending the file to mac-mini…"
    );
    expect(sendingWords("/api/paste-image?session=" + t + "&name=a.png", { method: "POST" })).toBe(
      "Sending the picture to mac-mini…"
    );
  });
  it("says nothing for a session here, words with no path, or a read", () => {
    expect(sendingWords("/api/instances/fix-login/send", { json: { text: "/a/b.png" } })).toBe("");
    expect(sendingWords("/api/instances/" + t + "/send", { json: { text: "hello" } })).toBe("");
    expect(sendingWords("/api/instances/" + t + "/send", { method: "GET" })).toBe("");
    expect(sendingWords("/api/paste-image?session=fix-login", { method: "POST" })).toBe("");
  });
});

describe("pasteNote", () => {
  it("reads the answer's paste_note", () => {
    expect(pasteNote(JSON.stringify({ sent: true, paste_note: "x.png is in Shared files" }))).toBe(
      "x.png is in Shared files"
    );
    expect(pasteNote(JSON.stringify({ sent: true }))).toBe("");
    expect(pasteNote("not json")).toBe("");
  });
});

function stubBrowser(answer: (url: string, init: RequestInit) => { status: number; body: unknown }) {
  const g = globalThis as Record<string, unknown>;
  g.document = {
    getElementById: () => null,
    createElement: () => ({
      style: {},
      classList: { add() {}, remove() {}, toggle() {}, contains: () => false },
      setAttribute() {},
      addEventListener() {},
      replaceChildren() {},
      remove() {},
    }),
    body: { appendChild() {} },
  };
  g.window = { innerWidth: 1200, innerHeight: 800 };
  const calls: { url: string; init: RequestInit }[] = [];
  g.fetch = vi.fn(async (url: string, init: RequestInit) => {
    calls.push({ url, init });
    const a = answer(url, init);
    return { status: a.status, ok: a.status < 400, text: async () => JSON.stringify(a.body) };
  });
  return calls;
}

describe("the person's requests", () => {
  afterEach(() => {
    delete (globalThis as Record<string, unknown>).fetch;
  });
  it("every request of the app's page carries the person header", async () => {
    const calls = stubBrowser(() => ({ status: 200, body: {} }));
    await api("/api/instances", {});
    await api("/api/instances/x/send", { json: { text: "hi" } });
    for (const c of calls) expect(new Headers(c.init.headers).get(PERSON_HEADER)).toBe("1");
    // The JSON content type is still there beside it.
    expect(new Headers(calls[1].init.headers).get("Content-Type")).toBe("application/json");
  });
});

describe("terminal paste", () => {
  let calls: { url: string; init: RequestInit }[];
  beforeEach(() => {
    calls = stubBrowser(() => ({ status: 200, body: { sent: true, paste_note: "x.png is in Shared files; the agent on mac-mini gets it" } }));
  });
  afterEach(() => {
    delete (globalThis as Record<string, unknown>).fetch;
  });
  it("ordinary text goes straight to the terminal: no request", () => {
    const term = { paste: vi.fn() } as unknown as Terminal;
    pasteText(term, "hello /compact world", "mac-mini::fix");
    expect((term.paste as ReturnType<typeof vi.fn>).mock.calls[0][0]).toBe("hello /compact world");
    expect(calls.length).toBe(0);
  });
  it("a path goes through the server's dialog-safe typing, never the PTY", async () => {
    const term = { paste: vi.fn() } as unknown as Terminal;
    pasteText(term, "/home/me/.mindflock/hub/gw97/Screenshot 2026-12-29 093918.png", "mac-mini::fix");
    await vi.waitFor(() => expect(calls.length).toBe(1));
    expect(term.paste).not.toHaveBeenCalled();
    expect(calls[0].url).toBe("/api/instances/" + encodeURIComponent("mac-mini::fix") + "/send");
    expect(JSON.parse(String(calls[0].init.body))).toEqual({
      text: "/home/me/.mindflock/hub/gw97/Screenshot 2026-12-29 093918.png",
      submit: false,
      dialog_safe: true,
    });
  });
  it("a window with no session (the assistant) pastes as before", () => {
    const term = { paste: vi.fn() } as unknown as Terminal;
    pasteText(term, "/a/b.png");
    expect(term.paste).toHaveBeenCalledWith("/a/b.png");
    expect(calls.length).toBe(0);
  });
});
