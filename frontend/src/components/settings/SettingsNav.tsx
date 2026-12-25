/** Settings' nav (SPEC §9.1), 256 px down the page's left side:
 *
 *   ← Back to your flock      closes the page: you are where you were
 *   Search settings (Ctrl+F)  the palette's settings index (SettingsSearch);
 *                             while you type, its results take the place of
 *                             the rows below, down to the foot (screens.css)
 *   Finish setting up · N     the setup checklist's row while anything is
 *                             left (the row is T-084's to grow: dismiss, ring)
 *   the five groups           a button per section, an icon each
 *   Projects                  one row per repo MindFlock knows
 *   Changed from default · N  the registry's count, opens the list
 *
 * Every section is always listed: there is no basic mode any more (SPEC
 * §9.1), so "Show all settings" is gone from the foot. Each button carries
 * `data-section` (the place it opens) and `data-screen` (the first of today's
 * screens it holds, the key older links and tests know). */

import { Fragment } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Icon } from "../../icons";
import type { RepoBaseRow } from "../../lib/repoBranches";
import { changedSettings, fetchSettingsSchema, withBrowserValues, type SettingsSchema } from "../../lib/settingsSchema";
import { orderedSteps, setupLeft, stepGroup } from "../setup/setupModel";
import { useSetup } from "../setup/useSetup";
import { SETTINGS_GROUPS, type SettingsPlace, type SettingsSectionDef } from "./SettingsDialog";
import { SettingsSearch } from "./SettingsSearch";

/** The words of the nav's first row. */
export const BACK_WORDS = "Back to your flock";

/** The query of the registry with this browser's values filled in: the nav's
 * count and the Changed from default list read it. */
export const SCHEMA_KEY = ["settings-schema"] as const;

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

/** "Finish setting up · 3 left" and what is left, in words ("Connect
 * GitHub, Connect your tracker"); null when nothing is. */
export function finishLine(status: Parameters<typeof setupLeft>[0]): { title: string; sub: string } | null {
  if (!status?.summary || status.summary.complete) return null;
  const left = setupLeft(status);
  if (left <= 0) return null;
  const names = orderedSteps(status)
    .filter((s) => stepGroup(s) !== "later" && !s.done && !s.skipped)
    .map((s) => s.title);
  return { title: "Finish setting up · " + left + " left", sub: names.join(", ") };
}

export interface SettingsNavProps {
  sections: readonly SettingsSectionDef[];
  place: SettingsPlace;
  /** Open a place (a target as the URL says it). */
  go(target: string): void;
  onBack(): void;
  /** The Finish setting up row: open the checklist. */
  onFinish(): void;
  /** A search pick: the screen key it opens (the row is revealed after). */
  onSearchPick(key: string): void;
  /** Whether the page is open (the nav's queries run only then). */
  open: boolean;
}

export function SettingsNav({ sections, place, go, onBack, onFinish, onSearchPick, open }: SettingsNavProps) {
  const setup = useSetup(open);
  const finish = finishLine(setup.data);
  const repos = useKnownRepos(open).data || [];
  const schema = useSettingsSchema(open).data;
  const changed = schema ? changedSettings(schema).length : null;
  const at = place.kind === "section" ? place.section : "";

  return (
    <nav id="settings-nav" className="set-nav" aria-label="Settings sections">
      <button type="button" className="set-nav-back" id="settings-back" onClick={onBack}>
        <Icon name="chev-l" size={14} />
        {BACK_WORDS}
      </button>
      <SettingsSearch onPick={onSearchPick} />
      {/* Phone width: one select instead of the list (screens.css). */}
      <select
        id="settings-nav-select"
        className="set-nav-select"
        aria-label="Settings section"
        value={at}
        onChange={(e) => go(e.target.value)}
      >
        {!at ? <option value="">…</option> : null}
        {sections.map((s) => (
          <option key={s.id} value={s.id}>
            {s.label}
          </option>
        ))}
      </select>
      {finish ? (
        <button
          type="button"
          className="set-nav-finish"
          id="settings-finish"
          title="Open the setup checklist"
          onClick={onFinish}
        >
          <span className="set-nav-finish-ring" aria-hidden="true">
            <Icon name="bird" size={12} />
          </span>
          <span className="set-nav-finish-title">{finish.title}</span>
          {finish.sub ? <span className="set-nav-finish-sub">{finish.sub}</span> : null}
        </button>
      ) : null}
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
