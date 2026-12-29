// A question typed in the top box (judge 6 newcomer 1): a question about
// MindFlock leads with "Ask how something works: …", a question about the
// person's code stays a send, and a stop with a slip in it leads with Stop all….
import { describe, expect, it } from "vitest";
import { asksAboutMindFlock, askRowLabel, looseStop, stopRequest } from "../components/omnibox/omniModel";
import { searchIndex } from "../lib/settingsSearch";
import { code } from "./sourceText";

const names = ["api-auth", "billing-export", "acme-api"];

describe("a question about MindFlock", () => {
  it.each([
    "how do I use this from my phone",
    "How do I use this from my phone?",
    "where is Needs you",
    "what does Needs you mean",
    "what does the bell mean?",
    "can I run two sessions at once",
    "how do I stop everything",
    "where are the settings",
    "how do I make a route",
    "how can I switch accounts",
    "is there a way to undo closing a session?",
    "how do I add a to-do",
    "where do scheduled tasks go",
    "what's new in 1.0 for my sessions",
  ])("asks how MindFlock works: %s", (q) => {
    expect(asksAboutMindFlock(q, names)).toBe(true);
  });

  it.each([
    "how does the login flow work in acme-api",
    "why does the test fail",
    "why does the date picker test flake in safari?",
    "how does useAuth refresh the token?",
    "where is the retry in src/api/client.ts",
    "what does parseAmount return for refunds?",
    "fix the typo in the README",
    "make the reset tokens last 15 minutes",
    "can you add a settings page to the dashboard?",
    "how do sessions expire in acme-api?",
    "@api-auth how do I see its route?",
    "how do I\nuse the phone",
  ])("stays a send: %s", (q) => {
    expect(asksAboutMindFlock(q, names)).toBe(false);
  });

  it("a session's name in the question is the person's own work", () => {
    expect(asksAboutMindFlock("how does api-auth pick its session?", names)).toBe(false);
    expect(asksAboutMindFlock("how does api-auth pick its session?", [])).toBe(true);
  });

  it("the row says what it does, cut when long", () => {
    expect(askRowLabel("how do I use this  from my phone")).toBe("Ask how something works: how do I use this from my phone");
    const long = askRowLabel("how do I " + "really ".repeat(20) + "use the phone");
    expect(long.endsWith("…")).toBe(true);
    expect(long.length).toBeLessThanOrEqual("Ask how something works: ".length + 70);
  });
});

describe("a stop with a slip in it", () => {
  it.each(["stop allstop everything", "stop stop all", "Stop all stop everything!", "pause allpause everything"])("is Stop all… first: %s", (t) => {
    expect(looseStop(t)).toBe(true);
  });
  it.each(["stop the server when the tests pass", "stop", "fix the stop button", "how do I stop everything", ""])("is not: %s", (t) => {
    // "stop" alone is stopRequest's exact form (it leads and refuses a send);
    // looseStop only adds the slips.
    if (t === "stop") expect(stopRequest(t, [])).toEqual({ kind: "all" });
    else expect(looseStop(t)).toBe(false);
  });
  it("is not sure enough to refuse a send: stopRequest does not take it", () => {
    expect(stopRequest("stop allstop everything", [])).toBeNull();
  });
});

describe("phone finds Your phone", () => {
  const sections = [
    { id: "notifications", label: "Notifications" },
    { id: "mobile", label: "Your phone" },
  ];
  it("a long question with 'phone' in it finds Your phone first", () => {
    const { hits } = searchIndex("how do I use this from my phone", null, { sections });
    expect(hits.length).toBeGreaterThan(0);
    expect(hits[0].title).toBe("Your phone");
    expect(hits.map((h) => h.title)).toContain("Phone alerts");
  });
  it("'phone' alone finds the Your phone section first", () => {
    const { hits } = searchIndex("phone", null, { sections });
    expect(hits[0].title).toBe("Your phone");
    expect(hits[0].kind).toBe("section");
    // The section, not the section and its own screen entry both.
    expect(hits.filter((h) => h.title === "Your phone").length).toBe(1);
  });
});

describe("the top box wiring", () => {
  const src = code("components/omnibox/TopBox.tsx");
  it("the ask row runs Ask how something works with the question", () => {
    expect(src).toContain("asksAboutMindFlock(text, [...names, wb.data?.repo?.name");
    expect(src).toContain('run: () => openAskHelp(text.trim())');
    // A session's name still wins: placeByCue's session place.
    expect(src).toContain('named1?.to?.kind !== "session"');
  });
  it("Send it stays in the list after the lead (the dispatch section is not dropped)", () => {
    const lead = src.indexOf('out.push({ id: "lead", label: "Best match", rows: [lead] })');
    const dispatch = src.indexOf('id: "dispatch",\n        label: "Dispatch",\n        rows: [{ key: "dispatch", kind: "dispatch", label: mode === "many"');
    expect(lead).toBeGreaterThan(0);
    expect(dispatch).toBeGreaterThan(lead);
  });
  it("the pop-up asks a question it was opened with", () => {
    const ask = code("components/helpAsk/AskHelp.tsx");
    expect(ask).toContain("useAskHelp.getState().pending");
    expect(ask).toContain("void askRef.current?.(pending, true)");
  });
});
