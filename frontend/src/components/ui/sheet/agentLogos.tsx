/** The agent logo sheet (agentLogos.html): all 44 bundled agents plus a
 * custom one with no logo, through <AgentLogo> at 14/16/22/40 px, in the dark
 * and the light Swallow neutrals, with the source file drawn plainly at 40 px
 * beside each, so "looks exactly like its file" can be checked by eye.
 * A dev page, not part of the bundle. */
import type { CSSProperties } from "react";
import { createRoot } from "react-dom/client";
import { AGENT_NAMES } from "../../../lib/agentNames";
import { AgentLogo, agentLogoSrc, type AgentLogoSize } from "../AgentLogo";

const SIZES: AgentLogoSize[] = [14, 16, 22, 40];

// The 1.0 Swallow values (SPEC §4.3), set here so the sheet stands alone.
const THEMES = {
  dark: { "--bg": "#111214", "--panel": "#17181b", "--panel-2": "#1d1f23", "--text": "#e4e5e9", "--muted": "#8d9099" },
  light: { "--bg": "#f4f4f5", "--panel": "#ffffff", "--panel-2": "#f0f0f2", "--text": "#1c1d21", "--muted": "#61646d" },
} as const;

const CSS = `
  body { margin: 0; font: 13px/1.4 Inter, system-ui, sans-serif; }
  .sheet { display: flex; }
  .side { flex: 1; padding: 16px 20px; background: var(--bg); color: var(--text); min-width: 0; }
  .side h1 { font-size: 15px; font-weight: 600; margin: 0 0 4px; }
  .side h2 { font-size: 11px; font-weight: 500; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; margin: 16px 0 6px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(210px, 1fr)); gap: 4px; }
  .cell { display: flex; align-items: center; gap: 10px; padding: 6px 8px; background: var(--panel); border-radius: 6px; }
  .sizes { display: flex; align-items: center; gap: 8px; }
  .src { width: 40px; height: 40px; display: block; }
  .src-none { width: 40px; height: 40px; }
  .name { font: 11px/1.2 "JetBrains Mono", ui-monospace, monospace; color: var(--muted); margin-left: auto; text-align: right; }
  .count { color: var(--muted); }
`;

const ALL = Object.keys(AGENT_NAMES);
const WITH = ALL.filter((a) => agentLogoSrc(a));
const WITHOUT = ALL.filter((a) => !agentLogoSrc(a));

function Cell({ agent, name }: { agent: string; name?: string }) {
  const src = agentLogoSrc(agent);
  return (
    <div className="cell">
      <div className="sizes">
        {SIZES.map((s) => (
          <AgentLogo key={s} agent={agent} name={name} size={s} />
        ))}
      </div>
      {src ? <img className="src" src={src} alt="" title="the source file, as is" /> : <span className="src-none" />}
      <span className="name">{agent}</span>
    </div>
  );
}

function Side({ theme }: { theme: keyof typeof THEMES }) {
  return (
    // colorScheme as the app sets it (tokens.css): a logo SVG that follows
    // prefers-color-scheme (codex, pi, auggie, autohand) then shows the
    // variant it shows in the app.
    <section className="side" style={{ ...THEMES[theme], colorScheme: theme } as CSSProperties} data-theme={theme}>
      <h1>
        Agent logos, {theme}{" "}
        <span className="count">
          · {WITH.length} logos · {WITHOUT.length} monograms · 14 / 16 / 22 / 40 px, then the file
        </span>
      </h1>
      <h2>Vendor logos</h2>
      <div className="grid">
        {WITH.map((a) => (
          <Cell key={a} agent={a} />
        ))}
      </div>
      <h2>No logo: grey monogram</h2>
      <div className="grid">
        {WITHOUT.map((a) => (
          <Cell key={a} agent={a} />
        ))}
        <Cell agent="my-cli" name="My CLI" />
      </div>
    </section>
  );
}

const only = new URLSearchParams(location.search).get("theme");
const sides = (only === "dark" || only === "light" ? [only] : ["dark", "light"]) as (keyof typeof THEMES)[];
createRoot(document.getElementById("sheet")!).render(
  <>
    <style>{CSS}</style>
    <div className="sheet">
      {sides.map((t) => (
        <Side key={t} theme={t} />
      ))}
    </div>
  </>
);
