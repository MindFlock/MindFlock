/// <reference types="vite/client" />
/** Agent logos (SPEC §4.6, tickets T-004 and T-013): every file in public/agents/ has a
 * PROVENANCE.md row and every row has a file; <AgentLogo> draws the file as
 * it is (no tile, no tint) and a grey monogram when there is none. */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import provenance from "../../public/agents/PROVENANCE.md?raw";
import {
  AGENT_LOGO_DIR,
  AgentLogo,
  BUNDLED_LOGOS,
  agentLogoSrc,
  monogramLetters,
  type AgentLogoProps,
} from "../components/ui/AgentLogo";

const fs = (await import(/* @vite-ignore */ "node:" + "fs")) as {
  readdirSync(p: string): string[];
  readFileSync(p: string): { subarray(a: number, b: number): { toString(enc: string): string } };
};
const crypto = (await import(/* @vite-ignore */ "node:" + "crypto")) as {
  createHash(alg: string): { update(data: unknown): { digest(enc: string): string } };
};
const at = (p: string) => decodeURIComponent(new URL(p, import.meta.url).pathname);
const DIR = at("../../public/agents/");

/** The logo files: everything in the folder but the provenance file itself. */
const files = fs.readdirSync(DIR).filter((f) => f !== "PROVENANCE.md" && !f.startsWith("."));

/** PROVENANCE.md's table rows: `| agent | file | where | date | sha | licence |`. */
const rows = provenance
  .split("\n")
  .filter((l) => /^\| [a-z0-9-]+ \| /.test(l))
  .map((l) => l.split("|").slice(1, -1).map((c) => c.trim()));

const render = (props: AgentLogoProps) => renderToStaticMarkup(createElement(AgentLogo, props));

describe("the folder and its provenance table", () => {
  it("has the 40 vendor logos (18 from T-004, 22 from T-013)", () => {
    expect(files.length).toBe(40);
  });

  it("every file has a row, and every row has a file", () => {
    const rowFiles = rows.map((r) => r[1]);
    expect(new Set(rowFiles).size).toBe(rowFiles.length);
    expect([...rowFiles].sort()).toEqual([...files].sort());
  });

  it("every row names the agent, where the file came from, a date and its licence or brand terms", () => {
    for (const [agent, file, where, date, , licence] of rows) {
      expect(file.replace(/\.(svg|png)$/, "")).toBe(agent);
      expect(where.length).toBeGreaterThan(10);
      expect(date).toMatch(/^\d{4}-\d{2}-\d{2}$/);
      if (/^https?:|https?:\/\//.test(where)) expect(where).toMatch(/https:\/\/\S+/);
      expect(licence?.length ?? 0, file).toBeGreaterThan(10);
    }
  });

  it("every logo fetched by T-013 points at the vendor's own site or repo, with the file's checksum", () => {
    const sha = (f: string) => crypto.createHash("sha256").update(fs.readFileSync(DIR + f)).digest("hex").slice(0, 12);
    const t013 = rows.filter((r) => r[3] === "2026-12-24");
    expect(t013.length).toBe(22);
    for (const [, file, where, , short] of t013) {
      expect(where, file).toMatch(/https:\/\/\S+/);
      expect(where, file).not.toMatch(/directory|catalog/i);
      expect(short, file).toBe(sha(file));
    }
  });

  it("every file is the kind its name says (no renamed or recoded files)", () => {
    for (const f of files) {
      const head = fs.readFileSync(DIR + f).subarray(0, 8).toString("latin1");
      if (f.endsWith(".png")) expect(head.slice(1, 4), f).toBe("PNG");
      else expect(f.endsWith(".svg"), f).toBe(true);
    }
  });
});

describe("BUNDLED_LOGOS", () => {
  it("names exactly the files in the folder, each under its provider id", () => {
    expect(Object.values(BUNDLED_LOGOS).sort()).toEqual([...files].sort());
    for (const [id, file] of Object.entries(BUNDLED_LOGOS)) expect(file.replace(/\.(svg|png)$/, "")).toBe(id);
  });
});

describe("agentLogoSrc", () => {
  it("serves a bundled agent's file from /agents/", () => {
    expect(agentLogoSrc("codex")).toBe(AGENT_LOGO_DIR + "codex.svg");
    expect(agentLogoSrc("gemini")).toBe("/agents/gemini.png");
  });

  it("is empty for an agent with no logo, so it gets the monogram", () => {
    expect(agentLogoSrc("rovo")).toBe("");
    expect(agentLogoSrc("muse")).toBe("");
    expect(agentLogoSrc("my-cli")).toBe("");
    expect(agentLogoSrc("codex", "")).toBe("");
    expect(agentLogoSrc("codex", null)).toBe("");
  });

  it("takes the server's logo for a custom agent, and refuses anything but a bare file name", () => {
    expect(agentLogoSrc("my-cli", "my-cli.svg")).toBe("/agents/my-cli.svg");
    expect(agentLogoSrc("x", "../secret.svg")).toBe("");
    expect(agentLogoSrc("x", "a/b.png")).toBe("");
    expect(agentLogoSrc("x", "logo.gif")).toBe("");
    expect(agentLogoSrc("x", "https://example.com/a.png")).toBe("");
  });
});

describe("<AgentLogo>", () => {
  it("draws the vendor's file as is: an <img> at the size, no tile or tint behind it", () => {
    for (const size of [12, 14, 16, 22, 40] as const) {
      const html = render({ agent: "claude", size });
      expect(html).toContain('src="/agents/claude.svg"');
      expect(html).toContain(`width="${size}"`);
      expect(html).toContain('alt="Claude Code"');
      expect(html).not.toMatch(/background|filter|opacity|border-radius|mix-blend/);
      expect(html).not.toContain("mf-agent-mono");
    }
  });

  it("is hidden from screen readers when its name is written beside it", () => {
    const html = render({ agent: "codex", decorative: true });
    expect(html).toContain('alt=""');
    expect(html).toContain('aria-hidden="true"');
  });

  it("gives an agent with no logo a grey monogram tile: --text on --panel-2, radius about 28 %", () => {
    const html = render({ agent: "rovo", size: 16 });
    expect(html).not.toContain("<img");
    expect(html).toContain("mf-agent-mono");
    expect(html).toContain("background:var(--panel-2)");
    expect(html).toContain("color:var(--text)");
    expect(html).toContain("border-radius:4px");
    expect(html).toContain('aria-label="Rovo Dev"');
    expect(html).toMatch(/>R<\/span>$/);
  });

  it("a custom TOML agent with no logo key gets the monogram, never a colour", () => {
    const html = render({ agent: "my-cli", name: "My CLI", size: 22 });
    expect(html).toContain("mf-agent-mono");
    expect(html).toMatch(/>MC<\/span>$/);
    expect(html).toContain("border-radius:6px");
    expect(html).not.toMatch(/#[0-9a-f]{3,8}\b|rgb|hsl/i);
  });

  it("a custom agent's logo from the server is drawn as a file", () => {
    expect(render({ agent: "my-cli", logo: "my-cli.png", size: 16 })).toContain('src="/agents/my-cli.png"');
  });

  it("never carries a state badge", () => {
    for (const props of [{ agent: "claude" }, { agent: "rovo" }]) {
      expect(render(props)).not.toMatch(/data-icon|st-|mf-icon/);
    }
  });
});

describe("monogramLetters", () => {
  it("one letter under 20 px, two at 20 px and up", () => {
    expect(monogramLetters("Devin", false)).toBe("D");
    expect(monogramLetters("Devin", true)).toBe("De");
    expect(monogramLetters("Kimi Code", true)).toBe("KC");
    expect(monogramLetters("mistral-vibe", true)).toBe("MV");
    expect(monogramLetters("pi", true)).toBe("Pi");
    expect(monogramLetters("", false)).toBe("?");
  });
});
