/** Settings' nav (SPEC §9.1), 256 px down the page's left side:
 *
 *   ← Back to your flock      closes the page: you are where you were
 *   Search settings (Ctrl+F)  the palette's settings index (SettingsSearch);
 *                             while you type, its results take the place of
 *                             the rows below, down to the foot (screens.css)
 *   Finish setting up · N     the setup checklist's row while anything is
 *                             left: its ring, × hides it to a small count by
 *                             Back (setup/SetupChip FinishSetupRow)
 *   the five groups           a button per section, an icon each
 *   Projects                  one row per repo MindFlock knows, with "N
 *                             overrides" when its page sets something
 *   Changed from default · N  the registry's count, opens the list
 *
 * Every section is always listed: there is no basic mode any more (SPEC
 * §9.1), so "Show all settings" is gone from the foot. Each button carries
 * `data-section` (the place it opens) and `data-screen` (the first of today's
 * screens it holds, the key older links and tests know). */

import { Fragment, useContext } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Icon } from "../../icons";
import type { RepoBaseRow } from "../../lib/repoBranches";
import { changedSettings, fetchSettingsSchema, SCHEMA_KEY, withBrowserValues, type SettingsSchema } from "../../lib/settingsSchema";
import { FinishSetupCount, FinishSetupRow } from "../setup/SetupChip";
import { SETTINGS_GROUPS, type SettingsPlace, type SettingsSectionDef } from "./SettingsDialog";
import { SettingsSearch } from "./SettingsSearch";
import { SettingsCtx } from "./useSettings";
import { Picker, type PickerItem } from "../ui/Picker";
import { overridesWords, projectOverrides } from "./screens/Project";

/** The words of the nav's first row. */
export const BACK_WORDS = "Back to your flock";

export { SCHEMA_KEY };

/** The registry with this browser's values filled in: the nav's count,
 * Changed from default and Settings search read it. */
export function useSettingsSchema(enabled: boolean) {
  return useQuery({
    queryKey: SCHEMA_KEY,
    queryFn: async (): Promise<SettingsSchema> => withBrowserValues(await fetchSettingsSchema()),
    staleTime: 15_000,
    enabled,
  });
}

/** The repos MindFlock knows (the projects list): the same list as Projects
 * & git's per-repo branches. */
export const REPOS_KEY = ["settings-repos"] as const;

export function useKnownRepos(enabled: boolean) {
  return useQuery({
    queryKey: REPOS_KEY,
    queryFn: async () => {
      const d = await api<{ repos?: RepoBaseRow[] }>("/api/repos/bases");
      return Array.isArray(d?.repos) ? d.repos : [];
    },
    staleTime: 60_000,
    enabled,
  });
}

/** A repo's short name: the last part of its slug or path. */
export function repoName(repo: string): string {
  const parts = String(repo || "").split("/").filter(Boolean);
  return parts[parts.length - 1] || repo;
}

/** "Finish setting up · 3 left" and what is left, in words ("GitHub, your
 * tracker, phone"); null when nothing is. The setup model's, where the chip
 * reads the same count. */
export { finishLine } from "../setup/setupModel";

export interface SettingsNavProps {
  sections: readonly SettingsSectionDef[];
  place: SettingsPlace;
  /** Open a place (a target as the URL says it). */
  go(target: string): void;
  onBack(): void;
  /** Unused: the Finish setting up row opens its own list
   * (setup/SetupChip). Kept so the page's call still type-checks. */
  onFinish?(): void;
  /** A search pick: the screen key it opens (the row is revealed after). */
  onSearchPick(key: string): void;
  /** Whether the page is open (the nav's queries run only then). */
  open: boolean;
}

/** The phone-width picker's items: every section, in the list's order. */
export function settingsNavItems(sections: readonly { id: string; label: string }[]): PickerItem[] {
  return sections.map((s) => ({ id: s.id, label: s.label }));
}

export function SettingsNav({ sections, place, go, onBack, onSearchPick, open }: SettingsNavProps) {
  const repos = useKnownRepos(open).data || [];
  const schema = useSettingsSchema(open).data;
  const changed = schema ? changedSettings(schema).length : null;
  const at = place.kind === "section" ? place.section : "";
  // "2 overrides" by a project: what its page sets apart from your defaults.
  const settings = useContext(SettingsCtx);
  const overrides = (repo: string) => (settings ? projectOverrides((g, f) => settings.get(g, f), repo).length : 0);

  return (
    <nav id="settings-nav" className="set-nav" aria-label="Settings sections">
      <div className="set-nav-backrow">
        <button type="button" className="set-nav-back" id="settings-back" onClick={onBack}>
          <Icon name="chev-l" size={14} />
          {BACK_WORDS}
        </button>
        <FinishSetupCount open={open} />
      </div>
      <SettingsSearch onPick={onSearchPick} schema={schema} />
      {/* Phone width: one ui/Picker instead of the list (screens.css). */}
      <span id="settings-nav-select" className="set-nav-select">
        <Picker
          label="Settings section"
          value={at || null}
          placeholder="Choose a section"
          onChange={go}
          items={settingsNavItems(sections)}
          searchPlaceholder="Find a section…"
        />
      </span>
      <FinishSetupRow open={open} />
      <div className="set-nav-list" data-tour="settings-sections">
        {SETTINGS_GROUPS.map((g) => {
          const list = sections.filter((s) => s.group === g.id);
          if (!list.length) return null;
          return (
            <Fragment key={g.id}>
              {/* Text, not a control: no Tab stop, no click. */}
              <div className="set-nav-group" role="presentation">
                {g.label}
              </div>
              {list.map((s) => (
                <button
                  type="button"
                  key={s.id}
                  className={"set-nav-item" + (at === s.id ? " active" : "")}
                  data-section={s.id}
                  data-screen={s.parts?.[0]?.screen}
                  aria-current={at === s.id ? "page" : undefined}
                  title={s.lede}
                  onClick={() => go(s.id)}
                >
                  <Icon name={s.icon} size={14} />
                  <span className="set-nav-label">{s.label}</span>
                </button>
              ))}
            </Fragment>
          );
        })}
        {repos.length ? (
          <>
            <div className="set-nav-group" role="presentation">
              Projects
            </div>
            {repos.map((r) => {
              const on = place.kind === "project" && place.repo === r.repo;
              return (
                <button
                  type="button"
                  key={r.repo}
                  className={"set-nav-item" + (on ? " active" : "")}
                  data-project={r.repo}
                  aria-current={on ? "page" : undefined}
                  title={r.repo}
                  onClick={() => go("projects/" + r.repo)}
                >
                  <Icon name="folder" size={14} />
                  <span className="set-nav-label">{repoName(r.repo)}</span>
                  {overrides(r.repo) ? (
                    <span className="set-nav-count" data-overrides={r.repo}>
                      {overridesWords(overrides(r.repo))}
                    </span>
                  ) : null}
                </button>
              );
            })}
          </>
        ) : null}
      </div>
      <div className="set-nav-foot">
        <button
          type="button"
          className={"set-nav-item" + (place.kind === "changed" ? " active" : "")}
          id="settings-changed"
          aria-current={place.kind === "changed" ? "page" : undefined}
          onClick={() => go("changed")}
        >
          <Icon name="edit" size={14} />
          <span className="set-nav-label">Changed from default</span>
          {changed !== null ? <span className="set-nav-count">{changed}</span> : null}
        </button>
      </div>
    </nav>
  );
}
