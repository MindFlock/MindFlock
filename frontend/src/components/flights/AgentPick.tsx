/** The agent a saved route's session starts with, as a short row of chips:
 * **Default · <the app's default>**, the agents installed on this computer
 * (a few, in the providers' order), the one already chosen, and **More…** —
 * which opens a search over every agent MindFlock knows. It replaces a wall of
 * 45 chips (every bundled provider) in the "When … starts" dialog.
 *
 * Pure parts (`agentShortList`, `agentMatches`) are exported for the test. */

import { useEffect, useId, useState, type JSX } from "react";
import { api } from "../../api/client";
import { ChipRow } from "./controls";

/** How many agents the short row shows besides Default. */
export const AGENT_SHORT_MAX = 4;

/** The chips the row shows before More…: the installed agents (providers'
 * order, at most `max`), and the chosen one when it isn't among them. With
 * nothing known about what is installed, the first `max` agents. */
export function agentShortList(
  names: readonly string[],
  installed: Record<string, boolean> | null,
  value: string,
  max = AGENT_SHORT_MAX
): string[] {
  const pool = installed ? names.filter((n) => installed[n] === true) : names.slice();
  const out = pool.slice(0, max);
  if (value && !out.includes(value)) out.push(value);
  return out;
}

/** The agents a search matches (case-insensitive, anywhere in the name). */
export function agentMatches(names: readonly string[], query: string): string[] {
  const q = query.trim().toLowerCase();
  return q ? names.filter((n) => n.toLowerCase().includes(q)) : names.slice();
}

/** Agent name → installed here (GET /api/providers/status); null = unknown. */
export function useInstalledAgents(): Record<string, boolean> | null {
  const [map, setMap] = useState<Record<string, boolean> | null>(null);
  useEffect(() => {
    let live = true;
    api<{ providers?: Array<{ name: string; installed?: boolean }> }>("/api/providers/status")
      .then((r) => {
        if (!live) return;
        const m: Record<string, boolean> = {};
        for (const p of r?.providers || []) if (p?.name) m[p.name] = p.installed === true;
        setMap(m);
      })
      .catch(() => live && setMap(null));
    return () => {
      live = false;
    };
  }, []);
  return map;
}

export function AgentPick({
  value,
  onChange,
  names,
  fallback,
  installed,
}: {
  value: string;
  onChange(program: string): void;
  /** Every agent MindFlock knows (GET /api/providers). */
  names: readonly string[];
  /** The app's default agent ("" = unknown). */
  fallback: string;
  installed: Record<string, boolean> | null;
}): JSX.Element {
  const [more, setMore] = useState(false);
  const [query, setQuery] = useState("");
  const searchId = useId();
  const short = agentShortList(names, installed, value);
  const rest = agentMatches(
    names.filter((n) => !short.includes(n)),
    query
  );
  // The short row names a missing chosen agent; the search list doesn't
  // repeat "(not installed)" on forty chips — one line under it says so.
  const label = (n: string) => (installed && installed[n] === false ? n + " (not installed)" : n);
  const missing = installed ? rest.filter((n) => installed[n] === false).length : 0;
  return (
    <div className="fl-agent-pick">
      <div className="fl-agent-row">
        <ChipRow
          label="Agent"
          value={value}
          options={[
            { value: "", label: fallback ? "Default · " + fallback : "Default", title: "The app's default agent (Settings → Agents)" },
            ...short.map((n) => ({ value: n, label: label(n) })),
          ]}
          onChange={onChange}
        />
        {names.length > short.length && (
          <button
            type="button"
            className="fl-pick fl-agent-more"
            aria-expanded={more}
            aria-controls={searchId}
            onClick={() => setMore((m) => !m)}
          >
            {more ? "Fewer" : "More…"}
          </button>
        )}
      </div>
      {more && (
        <div className="fl-agent-search" id={searchId}>
          <input
            type="search"
            className="fl-input"
            aria-label="Find an agent"
            placeholder={"Find one of " + names.length + " agents"}
            value={query}
            autoFocus
            onChange={(e) => setQuery(e.target.value)}
          />
          {rest.length ? (
            <ChipRow
              label="More agents"
              className="fl-agent-all"
              value={value}
              options={rest.map((n) => ({ value: n, label: n, title: installed && installed[n] === false ? "Not installed on this computer" : undefined }))}
              onChange={(n) => {
                onChange(n);
                setMore(false);
                setQuery("");
              }}
            />
          ) : (
            <p className="fl-fld-hint">No agent called “{query.trim()}”.</p>
          )}
          {missing > 0 && <p className="fl-fld-hint">Most of these aren&rsquo;t installed on this computer yet: Settings → Agents installs one.</p>}
        </div>
      )}
    </div>
  );
}
