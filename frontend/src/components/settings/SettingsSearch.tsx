/** "Search settings…" at the top of the Settings nav (SPEC §9.2, T-062).
 *
 * The box searches the settings index (lib/settingsSearch `searchIndex`):
 * the sections, every registry row (label, help, aliases with its old 0.24
 * names, its settings.json key) and the palette's curated entries, ranked
 * section > label > help > aliases — the same index the top box reads.
 * While you type, the results REPLACE the nav's list (the rows below step
 * aside): "12 settings match “budget”", then one row per hit — its
 * section's icon, the title with the match marked, "Section · Card" and
 * where the value lives ("All computers"). The first hit is preselected; ↑↓
 * move, Enter opens, Esc clears. At most 50, then "keep typing". A pick
 * lands on the row itself: its section (and drill-in) opened, its More
 * options fold opened, a 3 s tint and its control focused. */

import { useEffect, useRef, useState } from "react";
import { Icon } from "../../icons";
import { SEARCH_LIMIT, type SettingsSchema } from "../../lib/settingsSchema";
import { landOnHit, openTarget, searchIndex, type SearchHit } from "../../lib/settingsSearch";
import { Chip } from "../ui/Chip";
import { liveSections, resolvePlace, type SettingsSectionDef } from "./SettingsDialog";
import "./SettingsSearch.css";

/** The box's placeholder. The Ctrl+F hint is the one the list dialogs'
 *  filters carry (DialogFilter); "settings" is dropped so the hint fits the
 *  172px nav — the aria-label still says "Search settings". */
export const SEARCH_PLACEHOLDER = "Search settings… (Ctrl+F)";

/** Ctrl+F / Cmd+F (no Alt): the shortcut the box answers to. */
export function isFindKey(e: { key: string; ctrlKey: boolean; metaKey: boolean; altKey: boolean }): boolean {
  return (e.key === "f" || e.key === "F") && (e.ctrlKey || e.metaKey) && !e.altKey;
}

/** How many places match `query` in all (the count over the results). */
export function matchCount(query: string, schema?: SettingsSchema | null): number {
  return searchIndex(query, schema, { sections: liveSections() }).total;
}

/** "12 settings match “budget”". */
export function matchLine(n: number, query: string): string {
  return n + (n === 1 ? " setting matches" : " settings match") + " “" + query.trim() + "”";
}

/** The section a hit opens. */
export function hitSection(h: Pick<SearchHit, "open">, sections: readonly SettingsSectionDef[]): SettingsSectionDef | undefined {
  const p = resolvePlace(openTarget(h.open), sections);
  return p && p.kind === "section" ? sections.find((s) => s.id === p.section) : undefined;
}

/** A hit's second line: a registry row's "Section · Card"; a section's
 * own line; a curated entry's section and its line. */
export function subLine(h: SearchHit, sec: Pick<SettingsSectionDef, "label" | "lede"> | undefined): string {
  if (h.kind === "setting") return h.sub;
  if (h.kind === "section") return sec?.lede || "";
  return [sec?.label, h.sub].filter(Boolean).join(" · ");
}

/** `text` with its match marked. */
function Marked({ text, mark }: { text: string; mark: [number, number] | null }) {
  if (!mark) return <>{text}</>;
  return (
    <>
      {text.slice(0, mark[0])}
      <mark>{text.slice(mark[0], mark[1])}</mark>
      {text.slice(mark[1])}
    </>
  );
}

/** `onPick(key)`: the place a hit opens (the nav follows it); landing on
 * the row is the search's own. `schema` is the registry the nav holds
 * (null until read: the sections and curated entries still match). While there is a query
 * the results sit under the box and the nav's rows below them step aside
 * (screens.css, `.set-nav:has(.set-search-results)`), so they read as the
 * nav's list. */
export function SettingsSearch({ onPick, schema }: { onPick(key: string): void; schema?: SettingsSchema | null }) {
  const [q, setQ] = useState("");
  const [cursor, setCursor] = useState(0);
  const query = q.trim();
  const sections = liveSections();
  const found = query ? searchIndex(query, schema, { limit: SEARCH_LIMIT, sections }) : { hits: [], total: 0 };
  const hits = found.hits;
  const total = found.total;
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

  const pick = (h: SearchHit) => {
    setQ("");
    setCursor(0);
    onPick(openTarget(h.open));
    landOnHit(h);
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
          // The list exists only while something is typed: point at it then.
          aria-controls={query ? "settings-search-results" : undefined}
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
                  key={h.key}
                  data-hit={h.row || h.open}
                  className={"set-search-hit" + (i === cursor ? " active" : "")}
                  onMouseEnter={() => setCursor(i)}
                  onClick={() => pick(h)}
                >
                  <Icon name={sec?.icon || "gear"} size={14} />
                  <span className="set-search-text">
                    <span className="set-search-title">
                      <Marked text={h.title} mark={h.mark} />
                      {h.chips.map((c) => (
                        <Chip key={c} outline>
                          {c}
                        </Chip>
                      ))}
                    </span>
                    <span className="set-search-sub">{subLine(h, sec)}</span>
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
