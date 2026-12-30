/** Home's agent answering, live (components/home: ReplyView, ReplyActs,
 * homeApi's replyLine / elapsedWords): while it works, one line from what it
 * really does (the server reads it from the agent's transcript), the time so
 * far past 5 s and Stop; a second question waits visibly; a finished answer
 * keeps a quiet "How it got this" (a fold) and "Open Home's agent"; Esc in the
 * field never stops it; an end in words, never a line that sits forever. */

import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { ReplyView } from "../components/home/HomeThread";
import { ReplyActs } from "../components/home/homeActs";
import { elapsedWords, replyLine, replyOpen, tookWords, type HomeEntry, type HomeReply } from "../components/home/homeApi";
import { code, css } from "./sourceText";

const NOW = 1798572500;

function reply(over: Partial<HomeReply> = {}): HomeReply {
  return { state: "answering", text: "", rows: null, confirm: null, ...over };
}

function entry(r: HomeReply): HomeEntry {
  return {
    id: "e1",
    at: NOW - 30,
    from: { computer: "laptop", this_computer: true, via: "home" },
    text: "how is api-auth doing?",
    mode: "ask",
    legs: [{ id: "l1", text: "how is api-auth doing?", kind: "home", session: null, computer: "laptop", this_computer: true, state: "sent", session_state: null, line: null, why: null, undo: { can: false, words: "" } }],
    reply: r,
    kept: null,
    state: "working",
  } as HomeEntry;
}

const html = (r: HomeReply, extra: Record<string, unknown> = {}) => renderToStaticMarkup(createElement(ReplyView, { reply: r, since: NOW - 30, ...extra }));

describe("the line while it works", () => {
  it("says what the agent does now, in its words from the server", () => {
    const out = html(reply({ now: "Reading what api-auth last said", since: NOW - 3 }));
    expect(out).toContain("Reading what api-auth last said");
    expect(out).toContain('role="status"');
    expect(out).toContain('aria-live="polite"');
    expect(out).not.toContain("How it got this");
  });

  it("is one line that changes in place, its words never cut (a long one wraps)", () => {
    const rule = css("components/home/home.css");
    expect(rule).toMatch(/\.home-reply-live \{[^}]*min-height: 28px;/);
    expect(rule).toMatch(/\.home-reply-now \{[^}]*overflow-wrap: anywhere;/);
    expect(rule).not.toMatch(/\.home-reply-now \{[^}]*text-overflow/);
  });

  it("says waking, and what an open reply says without a step yet", () => {
    expect(replyLine(reply({ state: "waking" }))).toBe("Waking Home's agent…");
    expect(replyLine(reply({ state: "answering" }))).toBe("Working on an answer");
    expect(replyLine(reply({ state: "waiting" }))).toBe("Home's agent has it next.");
  });

  it("a second question waits visibly behind the first", () => {
    const out = html(reply({ queued: true, now: "Next, once the answer above is sent" }));
    expect(out).toContain("Next, once the answer above is sent");
    expect(out).toContain("home-reply-live is-queued");
  });

  it("read on another computer while Home's is off: says so, and what happens", () => {
    expect(replyLine(reply({ now: "Reading x" }), true)).toBe("Home's computer is off: the answer comes when it is back.");
    expect(replyLine(reply({ state: "waiting" }), true)).toBe("Waits for Home's computer to be back.");
  });

  it("shows the time so far once it passes 5 s", () => {
    const ms = (s: number) => (NOW + s) * 1000;
    expect(elapsedWords(NOW, ms(4))).toBe("");
    expect(elapsedWords(NOW, ms(12))).toBe("12 s");
    expect(elapsedWords(NOW, ms(65))).toBe("1 min 5 s");
    expect(elapsedWords(NOW, ms(120))).toBe("2 min");
    expect(elapsedWords(null, ms(120))).toBe("");
  });
});

describe("Stop, and what Esc does not do", () => {
  it("a visible Stop while it works (and while it waits its turn)", () => {
    for (const r of [reply(), reply({ state: "waking" }), reply({ queued: true })]) {
      const out = renderToStaticMarkup(createElement(ReplyActs, { entry: entry(r), here: true }));
      expect(out).toContain(">Stop<");
    }
  });

  it("while the agent waits at a question in its own terminal: Open Home's agent beside Stop, where it runs", () => {
    const asks = entry(reply({ agent_asks: true, now: "Waits at a question in its own terminal (a sign-in or a permission) before it can take yours: open Home's agent" }));
    const here = renderToStaticMarkup(createElement(ReplyActs, { entry: asks, here: true }));
    expect(here).toContain("Open Home&#x27;s agent");
    expect(here).toContain(">Stop<");
    expect(renderToStaticMarkup(createElement(ReplyActs, { entry: asks, here: false }))).not.toContain("Open Home");
    expect(renderToStaticMarkup(createElement(ReplyActs, { entry: entry(reply()), here: true }))).not.toContain("Open Home");
  });

  it("Stop is a person's press to /api/home/stop; Esc in the field never stops it", () => {
    const acts = code("components/home/homeActs.tsx");
    expect(acts).toContain('api<{ entry: HomeEntry }>("/api/home/stop", { method: "POST", json: { entry: entry.id } })');
    expect(acts).toContain("if (busy || !personPressed(ev)) return;");
    const field = code("components/home/HomeField.tsx");
    expect(field).not.toContain("/api/home/stop");
    expect(code("components/home/HomePane.tsx")).not.toContain("/api/home/stop");
  });

  it("a stopped answer is quiet, not an error", () => {
    const out = html(reply({ state: "failed", stopped: true, text: "Stopped. Ask again for a fresh answer." }));
    expect(out).toContain("is-stopped");
    expect(out).not.toContain("is-failed");
    expect(out).toContain("Stopped. Ask again for a fresh answer.");
  });

  it("a failure says what happened and what to do, with no live line left", () => {
    const out = html(reply({ state: "failed", text: "Home's agent stopped before it answered: its terminal closed. Ask again; it starts by itself." }));
    expect(out).toContain("is-failed");
    expect(out).toContain("Ask again");
    expect(out).not.toContain("home-reply-live");
    expect(replyOpen(reply({ state: "failed" }))).toBe(false);
  });
});

describe("a finished answer: how it got this", () => {
  const steps = [
    { at: NOW - 20, words: "Looking at your sessions" },
    { at: NOW - 15, words: "Reading what api-auth last said" },
    { at: NOW - 9, words: "Running pytest -q tests/auth", fail: true },
    { at: NOW - 2, words: "Sending the answer" },
  ];

  it("the answer with one quiet line under it, the steps folded", () => {
    const out = html(reply({ state: "done", text: "api-auth is green: 41 tests pass.", steps, took: 19 }), {
      acts: renderToStaticMarkup(createElement(ReplyActs, { entry: entry(reply({ state: "done" })), here: true })),
    });
    expect(out).toContain("api-auth is green: 41 tests pass.");
    expect(out).toContain('aria-expanded="false"');
    // The system's quiet button and its fold chevron (no ▸ glyph).
    expect(out).toMatch(/<button[^>]*class="btn btn-ghost btn-sm home-reply-how-btn"[^>]*aria-expanded="false"[^>]*>How it got this<svg/);
    expect(out).not.toMatch(/[▸▾]/);
    expect(out).not.toContain("Reading what api-auth last said"); // folded
  });

  it("Open Home's agent only where it runs, and only once it has the question", () => {
    const done = entry(reply({ state: "done", text: "ok" }));
    expect(renderToStaticMarkup(createElement(ReplyActs, { entry: done, here: true }))).toContain("Open Home&#x27;s agent");
    expect(renderToStaticMarkup(createElement(ReplyActs, { entry: done, here: false }))).toBe("");
    expect(renderToStaticMarkup(createElement(ReplyActs, { entry: entry(reply({ state: "waiting" })), here: true }))).toBe("");
    expect(code("components/home/homeActs.tsx")).toContain('else ui.toggleSpecial("chat");');
  });

  it("says how long it took", () => {
    expect(tookWords(19.4)).toBe("Took 19 s");
    expect(tookWords(75)).toBe("Took 1 min 15 s");
    expect(tookWords(null)).toBe("");
  });

  it("the steps open as a list: failed ones marked, its own words set apart", () => {
    const src = code("components/home/HomeThread.tsx");
    expect(src).toContain('<ol className="home-reply-steps">');
    expect(src).toContain('className={(st.fail ? "is-failed" : "") + (st.said ? " is-said" : "")}');
    expect(src).toContain("setShown((v) => !v)");
  });
});
