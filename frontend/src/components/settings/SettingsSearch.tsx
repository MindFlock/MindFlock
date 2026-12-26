/** "Search settings…" at the top of the Settings nav (SPEC §9.2).
 *
 * The box uses the palette's own index (palette/settingsSearch.ts — one list
 * of words for the top box and this box, synonyms included). While you type,
 * the results REPLACE the nav's list (the rows below step aside): "12 settings
 * match “budget”", then one row per hit — its section's icon, the title with
 * the match marked, and "Section · what is behind it". The first hit is
 * preselected; ↑↓ move, Enter opens, Esc clears. At most 50, then "keep
 * typing". A pick opens the section, scrolls to the row (opening a More
 * options fold around it) and tints it for a moment. */

import { useEffect, useRef, useState } from "react";
import { Icon } from "../../icons";
import { SEARCH_LIMIT } from "../../lib/settingsSchema";
import { LANDED_MS } from "../ui/Card";
import { revealInSettings, searchSettings, SETTINGS_SEARCH, settingsMatchScore, type SettingsSearchEntry } from "../palette/settingsSearch";
import { liveSections, resolvePlace, type SettingsSectionDef } from "./SettingsDialog";
import "./SettingsSearch.css";

/** As long as a landed row keeps its tint (SPEC §9.2: 3 s). */
const HIT_MS = LANDED_MS;

/** The box's placeholder. The Ctrl+F hint is the one the list dialogs'
 *  filters carry (DialogFilter); "settings" is dropped so the hint fits the
 *  172px nav — the aria-label still says "Search settings". */
export const SEARCH_PLACEHOLDER = "Search settings… (Ctrl+F)";

/** Ctrl+F / Cmd+F (no Alt): the shortcut the box answers to. */
export function isFindKey(e: { key: string; ctrlKey: boolean; metaKey: boolean; altKey: boolean }): boolean {
  return (e.key === "f" || e.key === "F") && (e.ctrlKey || e.metaKey) && !e.altKey;
}

/** Outline the matched control once its screen has rendered (the reveal
 * itself — scroll + open folds — is the palette's revealInSettings). */
function highlight(selector: string): void {
  let tries = 0;
  const look = () => {
    const el = document.querySelector<HTMLElement>("#settings-screens " + selector);
    if (!el) {
      if (++tries < 30) setTimeout(look, 35);
      return;
    }
    // A ui/Row takes ui/Card's landed tint (--sel); anything else the outline.
    const row = el.closest<HTMLElement>(".ui-row") || (el.classList.contains("ui-row") ? el : null);
    const mark = row || el;
    if (row) row.classList.add("is-landed");
    else mark.setAttribute("data-search-hit", "");
    setTimeout(() => {
      mark.removeAttribute("data-search-hit");
      mark.classList.remove("is-landed");
    }, HIT_MS);
  };
  setTimeout(look, 0);
}

/** How many entries match `query` in all (the count over the results). */
export function matchCount(query: string): number {
  const q = query.trim().toLowerCase();
  return q ? SETTINGS_SEARCH.filter((e) => settingsMatchScore(e, q) >= 0).length : 0;
}

/** "12 settings match “budget”". */
export function matchLine(n: number, query: string): string {
  return n + (n === 1 ? " setting matches" : " settings match") + " “" + query.trim() + "”";
}

/** A hit's title: the control after "Screen → ", else the label. */
export function hitTitle(e: SettingsSearchEntry): string {
  const i = e.label.indexOf(" → ");
  return i < 0 ? e.label : e.label.slice(i + 3);
}

/** The section a hit opens. */
export function hitSection(e: SettingsSearchEntry, sections: readonly SettingsSectionDef[]): SettingsSectionDef | undefined {
  const p = resolvePlace(e.key, sections);
  return p && p.kind === "section" ? sections.find((s) => s.id === p.section) : undefined;
}

/** `text` with the first match of `query` marked. */
function Marked({ text, query }: { text: string; query: string }) {
  const q = query.trim().toLowerCase();
  const at = q ? text.toLowerCase().indexOf(q) : -1;
  if (at < 0) return <>{text}</>;
  return (
    <>
      {text.slice(0, at)}
      <mark>{text.slice(at, at + q.length)}</mark>
      {text.slice(at + q.length)}
    </>
  );
}

/** `onPick(key)`: open the section that holds `key`. While there is a query
 * the results sit under the box and the nav's rows below them step aside
 * (screens.css, `.set-nav:has(.set-search-results)`), so they read as the
 * nav's list. */
export function SettingsSearch({ onPick }: { onPick(key: string): void }) {
  const [q, setQ] = useState("");
  const [cursor, setCursor] = useState(0);
  const query = q.trim();
  const hits = query ? searchSettings(query, SEARCH_LIMIT) : [];
  const total = query ? matchCount(query) : 0;
  const sections = liveSections();
  const inputRef = useRef<HTMLInputElement | null>(null);
  // Ctrl+F focuses this box instead of opening the browser's find bar, as in
  // Recently closed and every Intake tab (DialogFilter). Mounted only while
  // Settings is open, so the shortcut belongs to Settings only then. Capture,
  // so it beats the app's own document dispatcher and the browser.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!isFindKey(e)) return;
      e.preventDefault();
      e.stopPropagation();
      inputRef.current?.focus();
      inputRef.current?.select();
    };
    document.addEventListener("keydown", onKey, true);
    return () => document.removeEventListener("keydown", onKey, true);
  }, []);

  const pick = (e: SettingsSearchEntry) => {
    setQ("");
    setCursor(0);
    onPick(e.key);
    if (e.anchor) {
      revealInSettings(e.anchor);
      highlight(e.anchor);
    } else {
      document.getElementById("settings-screens")?.scrollTo?.({ top: 0 });
    }
  };

  return (
    <>
      <div className="set-search">
        <input
          ref={inputRef}
          type="search"
          id="settings-search"
          className="set-search-input"
          placeholder={SEARCH_PLACEHOLDER}
          aria-keyshortcuts="Control+F Meta+F"
          aria-label="Search settings"
          aria-controls="settings-search-results"
          autoComplete="off"
          spellCheck={false}
          value={q}
          onChange={(e) => {
            setQ(e.target.value);
            setCursor(0);
          }}
          onKeyDown={(e) => {
            if (e.key === "Escape" && q) {
              // Clear the box; the page itself closes only on a second press.
              e.preventDefault();
              setQ("");
            } else if (e.key === "ArrowDown" && hits.length) {
              e.preventDefault();
              setCursor((c) => (c + 1) % hits.length);
            } else if (e.key === "ArrowUp" && hits.length) {
              e.preventDefault();
              setCursor((c) => (c - 1 + hits.length) % hits.length);
            } else if (e.key === "Enter" && hits.length) {
              e.preventDefault();
              pick(hits[Math.min(cursor, hits.length - 1)]);
            }
          }}
        />
      </div>
      {query ? (
        <div id="settings-search-results" className="set-search-results" role="listbox" aria-label="Matching settings">
          <div className="set-nav-group set-search-count" role="presentation">
            {matchLine(total, query)}
          </div>
          {hits.length ? (
            hits.map((h, i) => {
              const sec = hitSection(h, sections);
              return (
                <button
                  type="button"
                  role="option"
                  aria-selected={i === cursor}
                  key={h.label}
                  className={"set-search-hit" + (i === cursor ? " active" : "")}
                  onMouseEnter={() => setCursor(i)}
                  onClick={() => pick(h)}
                >
                  <Icon name={sec?.icon || "gear"} size={14} />
                  <span className="set-search-text">
                    <span className="set-search-title">
                      <Marked text={hitTitle(h)} query={query} />
                    </span>
                    <span className="set-search-sub">{[sec?.label, h.sub].filter(Boolean).join(" · ")}</span>
                  </span>
                </button>
              );
            })
          ) : (
            <p className="set-search-none">No setting matches “{query}”.</p>
          )}
          {total > hits.length ? <p className="set-search-none">Keep typing to narrow it down.</p> : null}
        </div>
      ) : null}
    </>
  );
}
