import { describe, expect, it } from "vitest";
import { cleanClaudeSelection, displayWidth, quoteBarCol } from "../lib/claudeCopy";
import { findQuoteBlock, quoteBlockText, quoteFromTranscript } from "../lib/quoteBlock";

/** Claude Code's blockquote: "▎ " in front of every row, the text wrapped at
 * the pane's width (stopping one column short of the edge), "▎" alone
 * between paragraphs. ``lead``: what comes before the bar (the gutter). */
function drawQuote(paras: string[], cols: number, lead = "  "): string[] {
  const rows: string[] = [];
  paras.forEach((p, k) => {
    if (k) rows.push(lead + "▎");
    let row = "";
    for (const word of p.split(" ")) {
      const next = row ? row + " " + word : lead + "▎ " + word;
      if (row && displayWidth(next) > cols - 1) {
        rows.push(row);
        row = lead + "▎ " + word;
      } else row = next;
    }
    rows.push(row);
  });
  return rows;
}

const TAKEDOWN =
  "When a takedown is filed, the takedown system can ask SiteCheck for a fresh screenshot of the URL. SiteCheck loads it and returns the picture plus a verdict: gone (domain dead, error page, suspended or parked), content removed, or still up. That picture lands in the ticket as proof the takedown worked, or as a sign it hasn't yet.";
const SECOND = "Nothing changes for the analyst: the screenshot shows up on its own, a minute after the takedown is filed.";

describe("cleanClaudeSelection: blockquotes", () => {
  it("the owner's example, as Claude Code drew it, copies as one paragraph", () => {
    const sel = [
      "  ▎ When a takedown is filed, the takedown system can ask SiteCheck for a fresh screenshot",
      "  ▎ of the URL. SiteCheck loads it and returns the picture plus a verdict: gone (domain",
      "  ▎ dead, error page, suspended or parked), content removed, or still up. That picture lands",
      "  ▎ in the ticket as proof the takedown worked, or as a sign it hasn't yet.",
    ].join("\n");
    expect(cleanClaudeSelection(sel, 93)).toBe(TAKEDOWN);
  });

  it("rejoins a quote wrapped at 90 columns and drops every bar", () => {
    const rows = drawQuote([TAKEDOWN], 90);
    expect(rows.length).toBeGreaterThan(3); // really wrapped
    const out = cleanClaudeSelection(rows.join("\n"), 90);
    expect(out).toBe(TAKEDOWN);
    expect(out).not.toContain("▎");
  });

  it("keeps a quote's paragraphs apart", () => {
    const rows = drawQuote([TAKEDOWN, SECOND], 90);
    expect(cleanClaudeSelection(rows.join("\n"), 90)).toBe(TAKEDOWN + "\n\n" + SECOND);
  });

  it("a paragraph break drawn as an empty row works the same", () => {
    const rows = [...drawQuote([TAKEDOWN], 90), "", ...drawQuote([SECOND], 90)];
    expect(cleanClaudeSelection(rows.join("\n"), 90)).toBe(TAKEDOWN + "\n\n" + SECOND);
  });

  it("a list inside a quote keeps one line per item", () => {
    const sel = [
      "  ▎ Three outcomes:",
      "  ▎ - gone: the domain is dead, shows an error page, or is suspended or parked by the",
      "  ▎   registrar",
      "  ▎ - content removed",
      "  ▎ - still up",
    ].join("\n");
    expect(cleanClaudeSelection(sel, 90)).toBe(
      [
        "Three outcomes:",
        "- gone: the domain is dead, shows an error page, or is suspended or parked by the registrar",
        "- content removed",
        "- still up",
      ].join("\n")
    );
  });

  it("never joins a quote row with the message text around it", () => {
    const full = "● " + "word ".repeat(17).trim(); // reaches the edge at 90
    const sel = [full, ...drawQuote([TAKEDOWN], 90), "  A short line after it."].join("\n");
    const out = cleanClaudeSelection(sel, 90).split("\n");
    expect(out).toEqual([full.slice(2), TAKEDOWN, "A short line after it."]);
  });

  it("a message that starts with a quote", () => {
    const rows = drawQuote([TAKEDOWN], 90);
    rows[0] = "⏺" + rows[0].slice(1);
    expect(cleanClaudeSelection(rows.join("\n"), 90)).toBe(TAKEDOWN);
  });

  it("a drag that starts inside the quote's text (no bar on the first row)", () => {
    const rows = drawQuote([TAKEDOWN], 90);
    const sel = [rows[0].slice(4), ...rows.slice(1)].join("\n");
    expect(cleanClaudeSelection(sel, 90, 4)).toBe(TAKEDOWN);
  });

  it("real box drawing stays chrome", () => {
    const table = ["  ┌────┬────┐", "  │ a  │ b  │", "  └────┴────┘"];
    const sel = ["● Here:", ...table, "  ▎ quoted"].join("\n");
    expect(cleanClaudeSelection(sel, 40)).toBe(["Here:", ...table.map((r) => r.slice(2)), "quoted"].join("\n"));
    // A bar glued to more block characters is a meter, not a quote.
    expect(quoteBarCol("  ▎▎▎▎ 40%")).toBe(-1);
    expect(quoteBarCol("  ▎ quoted")).toBe(2);
    expect(quoteBarCol("  ▎")).toBe(2);
    expect(quoteBarCol("⏺ ▎ quoted")).toBe(2);
  });
});

/** A buffer: rows of text, read the way the pane reads xterm's. */
function buffer(rows: string[]) {
  return [(i: number) => rows[i], rows.length] as const;
}

describe("findQuoteBlock", () => {
  const quote = drawQuote([TAKEDOWN, SECOND], 90);
  const screen = ["● A version Molly could use:", "", ...quote, "", "  Want me to send it?", "", "─".repeat(90), "❯ "];
  const first = 2;
  const last = first + quote.length - 1;

  it("finds the whole block from any of its rows", () => {
    for (const y of [first, first + 2, last]) {
      const b = findQuoteBlock(...buffer(screen), y)!;
      expect([b.start, b.end, b.cut]).toEqual([first, last, false]);
      expect(quoteBlockText(b, 90)).toBe(TAKEDOWN + "\n\n" + SECOND);
    }
  });

  it("is null off a quote", () => {
    expect(findQuoteBlock(...buffer(screen), 0)).toBeNull();
    expect(findQuoteBlock(...buffer(screen), last + 2)).toBeNull();
  });

  it("bridges one empty row between paragraphs, not two", () => {
    const a = drawQuote([TAKEDOWN], 90);
    const b = drawQuote([SECOND], 90);
    const one = findQuoteBlock(...buffer([...a, "", ...b]), 0)!;
    expect(one.end).toBe(a.length + b.length);
    const two = findQuoteBlock(...buffer([...a, "", "", ...b, "  after"]), 0)!;
    expect(two.end).toBe(a.length - 1);
  });

  it("a quote at the top of the buffer may be cut: it says so", () => {
    const scrolled = screen.slice(first + 3);
    const b = findQuoteBlock(...buffer(scrolled), 1)!;
    expect(b.start).toBe(0);
    expect(b.cut).toBe(true);
  });
});

describe("quoteFromTranscript", () => {
  const md = [
    "## Assistant",
    "A version Molly could use:",
    "",
    "> When a takedown is filed, the takedown system can ask **SiteCheck** for a fresh",
    "> screenshot of the URL. SiteCheck loads it and returns the picture plus a verdict: gone (domain dead, error page, suspended or parked), content removed, or still up. That picture lands in the ticket as proof the takedown worked, or as a sign it hasn't yet.",
    ">",
    "> " + SECOND,
    "",
    "Want me to send it?",
  ].join("\n");

  it("finds the whole quote from the part still on screen", () => {
    const visible = quoteBlockText(findQuoteBlock(...buffer(drawQuote([TAKEDOWN, SECOND], 90).slice(3)), 0)!, 90);
    expect(quoteFromTranscript(md, visible)).toBe(TAKEDOWN + "\n\n" + SECOND);
  });

  it("the latest matching quote wins; no match is null", () => {
    const twice = "> old: " + SECOND + "\n\ntext\n\n> " + SECOND;
    expect(quoteFromTranscript(twice, "shows up on its own")).toBe(SECOND);
    expect(quoteFromTranscript(md, "nothing like this")).toBeNull();
    expect(quoteFromTranscript("no quotes here", "x")).toBeNull();
  });
});
