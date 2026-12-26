/** `<AgentLogo agent size>`: which agent runs a session, shown by that
 * vendor's own logo (SPEC §4.6).
 *
 * The logo is drawn exactly as its file came: no recolouring, no tile, no
 * tint behind it, no state badge on it. The files live in
 * `frontend/public/agents/` (served at `/agents/<file>`), one per agent,
 * named by provider id, each with a row in that folder's PROVENANCE.md.
 *
 * An agent with no logo (a few of the catalogue, and every custom TOML agent
 * without a `logo` key) gets a neutral grey monogram tile: the first letter
 * of its name, two letters at 20 px and up, in `--text` on `--panel-2`,
 * corners about 28 % of its size. No hue, no colour from a hash. A logo file
 * that fails to load falls back to the same tile.
 *
 *   size   place
 *   12     bottom-bar usage item
 *   14     tile agent tab, omnibox rows
 *   16     card head, phone cards, route agent stops, toasts and bell
 *   22     usage popover, New window agent picker, Settings › Agents
 *   40     first-run agent tiles
 *
 * In JSX:   <AgentLogo agent="codex" size={16} />
 *           <AgentLogo agent={p.name} logo={p.logo} name={p.label} size={22} />
 *
 * `logo` and `name` come from `/api/providers` (`logo`, `label`); left out,
 * a bundled agent uses its own file and product name. A logo is only ever
 * used to identify that vendor's agent: never for a state, action or view. */
import { useState, type CSSProperties } from "react";
import { agentName } from "../../lib/agentNames";

export type AgentLogoSize = 12 | 14 | 16 | 22 | 40;

/** The logo file of each bundled agent, by provider id. Mirrors the `logo`
 * keys in backend/providers/config.py; the agentLogos vitest keeps it, the
 * folder and PROVENANCE.md in step. */
export const BUNDLED_LOGOS: Readonly<Record<string, string>> = {
  claude: "claude.svg",
  codex: "codex.svg",
  aider: "aider.svg",
  amp: "amp.png",
  antigravity: "antigravity.png",
  cline: "cline.png",
  copilot: "copilot.png",
  crush: "crush.png",
  cursor: "cursor.png",
  droid: "droid.png",
  gemini: "gemini.png",
  goose: "goose.png",
  grok: "grok.png",
  hermes: "hermes.png",
  kiro: "kiro.png",
  "mistral-vibe": "mistral-vibe.png",
  opencode: "opencode.png",
  qwen: "qwen.png",
  ante: "ante.png",
  auggie: "auggie.svg",
  autohand: "autohand.svg",
  codebuddy: "codebuddy.svg",
  "command-code": "command-code.png",
  continue: "continue.png",
  devin: "devin.png",
  dsh: "dsh.png",
  freebuff: "freebuff.png",
  jcode: "jcode.png",
  kilo: "kilo.svg",
  kimi: "kimi.png",
  omp: "omp.svg",
  openclaude: "openclaude.svg",
  openclaw: "openclaw.svg",
  pi: "pi.svg",
  "prime-agent": "prime-agent.png",
  qoder: "qoder.svg",
  "qoder-cn": "qoder-cn.svg",
  reasonix: "reasonix.svg",
  trae: "trae.png",
  zcode: "zcode.png",
};

/** Where the logo files are served. */
export const AGENT_LOGO_DIR = "/agents/";

const LOGO_FILE_RE = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}\.(?:svg|png)$/;

/** The URL of an agent's logo, or "" when it has none (→ monogram).
 * `logo` undefined = the bundled file for that id; "" or null = none; a
 * name that is not a bare .svg/.png file name is refused (the server
 * validates the same way). */
export function agentLogoSrc(agent: string, logo?: string | null): string {
  const file = logo === undefined ? BUNDLED_LOGOS[agent] || "" : logo || "";
  return LOGO_FILE_RE.test(file) ? AGENT_LOGO_DIR + file : "";
}

/** The monogram's letters: one, or two when the tile is big enough
 * ("Kimi Code" → "KC", "Devin" → "De"). */
export function monogramLetters(name: string, two: boolean): string {
  const words = name.trim().split(/[\s_-]+/).filter(Boolean);
  if (!words.length) return "?";
  const first = words[0].charAt(0).toUpperCase();
  if (!two) return first;
  if (words.length > 1) return first + words[1].charAt(0).toUpperCase();
  return first + words[0].charAt(1).toLowerCase();
}

export type AgentLogoProps = {
  /** The provider id ("claude", "codex", a custom TOML's name). */
  agent: string;
  /** The logo file from `/api/providers`; leave out for a bundled agent. */
  logo?: string | null;
  /** The display name from `/api/providers` (`label`); leave out to use the
   * product name of a bundled agent, or the id capitalised. */
  name?: string;
  size?: AgentLogoSize;
  /** The agent's name is written right beside it: hide the logo from screen
   * readers so the name is not read twice. */
  decorative?: boolean;
  className?: string;
};

export function AgentLogo({ agent, logo, name, size = 16, decorative, className }: AgentLogoProps) {
  const label = (name && name.trim()) || agentName(agent);
  const src = agentLogoSrc(agent, logo);
  const [failed, setFailed] = useState("");
  const a11y = decorative ? { "aria-hidden": true as const } : { role: "img", "aria-label": label };
  const cls = "mf-agent-logo" + (className ? " " + className : "");

  if (src && failed !== src) {
    return (
      <img
        className={cls}
        data-agent={agent}
        src={src}
        width={size}
        height={size}
        alt={decorative ? "" : label}
        aria-hidden={decorative ? true : undefined}
        draggable={false}
        style={{ display: "block", flex: "none", width: size, height: size, objectFit: "contain" }}
        onError={() => setFailed(src)}
      />
    );
  }

  const two = size >= 20;
  const tile: CSSProperties = {
    display: "inline-grid",
    placeItems: "center",
    flex: "none",
    width: size,
    height: size,
    borderRadius: Math.round(size * 0.28),
    background: "var(--panel-2)",
    color: "var(--text)",
    fontSize: Math.round(size * (two ? 0.42 : 0.6)),
    fontWeight: 600,
    lineHeight: 1,
    letterSpacing: 0,
    userSelect: "none",
  };
  return (
    <span className={cls + " mf-agent-mono"} data-agent={agent} style={tile} {...a11y}>
      {monogramLetters(label, two)}
    </span>
  );
}

/** An agent as a ui/Picker row, its logo in front: every list of agents
 * looks the same (SPEC §4.6). `label` when the row says more than the id. */
export function agentPickerItem(agent: string, label: string = agent) {
  return { id: agent, label, logo: <AgentLogo agent={agent} size={16} decorative /> };
}
