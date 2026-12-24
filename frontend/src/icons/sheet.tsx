/** The icon sheet (sheet.html): every glyph at 12/14/16/18 px in the dark and
 * the light Swallow neutrals, and the nine states at 18 px without colour so
 * each can be told apart by shape alone. A dev page, not part of the bundle. */
import { createRoot } from "react-dom/client";
import { Icon } from "./Icon";
import { ICON_FAMILIES, ICON_NAMES, STATE_WORD, type IconName, type IconSize } from "./names";

const SIZES: IconSize[] = [12, 14, 16, 18];

// The 1.0 Swallow values (SPEC §4.3), set here so the sheet stands alone.
const THEMES = {
  dark: { "--bg": "#111214", "--panel": "#17181b", "--border": "#2b2d32", "--text": "#e4e5e9", "--muted": "#8d9099", "--attn": "#d4a64a", "--danger": "#d9644f", "--done": "#5ea97a" },
  light: { "--bg": "#f4f4f5", "--panel": "#ffffff", "--border": "#dcdde1", "--text": "#1c1d21", "--muted": "#61646d", "--attn": "#a87410", "--danger": "#c0432a", "--done": "#2f7d4f" },
} as const;

const CSS = `
  body { margin: 0; font: 13px/1.4 Inter, system-ui, sans-serif; }
  .sheet { display: flex; }
  .side { flex: 1; padding: 16px 20px; background: var(--bg); color: var(--text); min-width: 0; }
  .side h1 { font-size: 15px; font-weight: 600; margin: 0 0 4px; }
  .side h2 { font-size: 11px; font-weight: 500; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; margin: 16px 0 6px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(118px, 1fr)); gap: 4px; }
  .cell { display: flex; flex-direction: column; gap: 4px; padding: 6px; background: var(--panel); border-radius: 6px; }
  .sizes { display: flex; align-items: center; gap: 8px; height: 20px; }
  .name { font: 11px/1.2 "JetBrains Mono", ui-monospace, monospace; color: var(--muted); }
  .plain { display: flex; gap: 14px; flex-wrap: wrap; }
  .plain .cell { align-items: center; color: var(--text); }
  .plain .mf-icon { color: var(--text) !important; }
  .count { color: var(--muted); }
`;

function Side({ theme }: { theme: keyof typeof THEMES }) {
  return (
    <section className="side" style={THEMES[theme] as React.CSSProperties} data-theme={theme}>
      <h1>
        Icons, {theme} <span className="count">· {ICON_NAMES.length} glyphs · 12 / 14 / 16 / 18 px</span>
      </h1>
      <h2>States at 18 px, no colour</h2>
      <div className="plain">
        {ICON_FAMILIES.States.map((n) => (
          <div className="cell" key={n}>
            <Icon name={n} size={18} label={STATE_WORD[n]} />
            <span className="name">{STATE_WORD[n]}</span>
          </div>
        ))}
      </div>
      {Object.entries(ICON_FAMILIES).map(([family, names]) => (
        <div key={family}>
          <h2>{family}</h2>
          <div className="grid">
            {(names as readonly IconName[]).map((n) => (
              <div className="cell" key={n}>
                <div className="sizes">
                  {SIZES.map((s) => (
                    <Icon key={s} name={n} size={s} />
                  ))}
                </div>
                <span className="name">{n}</span>
              </div>
            ))}
          </div>
        </div>
      ))}
    </section>
  );
}

function Sheet() {
  const only = new URLSearchParams(location.search).get("theme");
  const themes = (only === "dark" || only === "light" ? [only] : ["dark", "light"]) as (keyof typeof THEMES)[];
  return (
    <>
      <style>{CSS}</style>
      <div className="sheet">
        {themes.map((t) => (
          <Side key={t} theme={t} />
        ))}
      </div>
    </>
  );
}

createRoot(document.getElementById("sheet")!).render(<Sheet />);
