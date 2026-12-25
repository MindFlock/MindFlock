/** Settings as a page (SPEC §9.1, OD-17): under the two top bars, over the
 * view you came from, which stays mounted beneath it, so Esc, "← Back to
 * your flock" or the gear again (lib/openSettings) puts you back on the same
 * tile, the same Routes tab, the same card.
 *
 * Where you are is the store's: Settings is open while `openDialog` is
 * "settings", and `dialogTarget` is the place, said as the URL says it
 * (`#settings/<section>[/<sub>]`, lib/surfaceHash). Every link that names a
 * place lands: a section id, one of today's screen keys (`openSettings(
 * "connections")`, an old `#settings/connections`), a feature name
 * (screenKeys.ts). The page rewrites the target to the new form once it has
 * landed, so the URL reads `#settings/health` from then on; moving around the
 * nav replaces the history entry, so Back leaves Settings rather than
 * stepping through it. Opened with no place (the gear, Ctrl+,) it lands
 * where you last were this page life, else on the default screen, with the
 * search box focused.
 *
 * It is still the shared modal shell underneath (components/Modal): the one
 * Escape stack (a sign-in window over Settings closes the window first), the
 * keyboard guard (Ctrl+W never ends a session behind the page) and focus
 * handed back on the way out. While the first-run card is up (z 790) the
 * page draws above it, so a "Set up…" link from the card opens where you can
 * see it, and leaving returns to the card.
 *
 * A section's content is its screens (SettingsDialog.tsx SCREENS), one under
 * the other, or, for a section with no screen of its own (Keyboard, New work,
 * Routes & checks), its registry rows (SectionRows.tsx) and a button to where
 * the rest is edited. Every section is always in the nav; there is no basic
 * mode (SPEC §9.1). */

import { useEffect, useLayoutEffect, useMemo, useRef, type RefObject } from "react";
import { DEFAULT_SETTINGS_SCREEN, showSettingsPlace } from "../../lib/openSettings";
import { lastSettingsScreen, rememberSettingsScreen } from "../../lib/settingsLastScreen";
import { openRoutesView } from "../../lib/viewMode";
import { usedLine, usedNote } from "../../lib/repoBranches";
import { changedSettings, scopeChip, whereLine, type SettingDef } from "../../lib/settingsSchema";
import { normalizeRepo } from "../../lib/repoBranches";
import { TOURS } from "../../lib/tours";
import { useUi } from "../../state/store";
import { Modal } from "../Modal";
import { LEGACY_SCREEN_TABS } from "../intake/IntakeDialog";
import { TourButton } from "../onboarding/TourButton";
import { useAutoTour } from "../onboarding/useAutoTour";
import { Button } from "../ui/Button";
import { useModalFocus } from "../ui/Dialog";
import { Card } from "../ui/Card";
import { Row } from "../ui/Row";
import { Icon } from "../../icons";
import {
  liveSections,
  placeScreen,
  placeTarget,
  resolvePlace,
  ScreenSection,
  SCREENS,
  stackedParts,
  type ScreenProps,
  type SettingsDoor,
  type SettingsPart,
  type SettingsPlace,
  type SettingsSectionDef,
} from "./SettingsDialog";
import { repoName, SettingsNav, useKnownRepos, useSettingsSchema } from "./SettingsNav";
import { noteTouched } from "./savedCue";
import { SectionRows, type SurfaceDoor } from "./SectionRows";
import { ROUTE_ROWS } from "./screens/Workspace";
import { SettingsCtx, useSettings, useSettingsModel } from "./useSettings";

/** Where the page lands for `target`: the place it names, else where you
 * last were, else the default screen. Pure, for the test. */
export function landingPlace(
  target: string | null | undefined,
  sections: readonly SettingsSectionDef[],
  last: string | null = lastSettingsScreen()
): SettingsPlace {
  return (
    resolvePlace(target, sections) ||
    resolvePlace(last, sections) ||
    resolvePlace(DEFAULT_SETTINGS_SCREEN, sections) || { kind: "section", section: sections[0].id, sub: "" }
  );
}

const screenDef = (key: string) => SCREENS.find((s) => s.key === key);

/** The first-run card is on screen (components/firstrun, z 790). */
function firstRunShowing(): boolean {
  return typeof document !== "undefined" && !!document.querySelector?.(".fr-layer");
}

/** Over the first-run card the page joins ui/Dialog's focus stack (the card
 * keeps focus inside itself while it is the top of that stack), so focus is
 * on the page, and the card's keys (Esc skips setup) cannot act on what is
 * hidden beneath it. Only then: the top bars are not on screen, and over the
 * app the page must let focus go to them. */
function HoldFocus({ panel }: { panel: RefObject<HTMLElement | null> }) {
  useModalFocus(panel);
  return null;
}

/** The page's head: the crumb, the title (20) and one line. */
function PageHead({ crumb, title, lede, help }: { crumb: React.ReactNode; title: string; lede?: string; help?: React.ReactNode }) {
  return (
    <header className="set-page-head">
      <div className="set-page-crumb">{crumb}</div>
      <div className="set-page-title-row">
        <h1 className="set-page-title" id="settings-title">
          {title}
        </h1>
        {help}
      </div>
      {lede ? <p className="set-page-lede">{lede}</p> : null}
    </header>
  );
}

/** The doors of the sections whose editor lives elsewhere: a card that
 * leads the section's registry rows. */
const DOORS: Record<SettingsDoor, { card: string; label: string; line: string; button: string }> = {
  keyboard: {
    card: "Shortcuts",
    label: "Change a shortcut",
    line: "Click one in the shortcut sheet to change it; each has its own reset",
    button: "Open the shortcut sheet",
  },
  incoming: {
    card: "Where new work comes from",
    label: "Sources",
    line: "Ticket sources, pull requests and issues are set in Incoming",
    button: "Edit in Incoming",
  },
  routes: {
    card: "Routes",
    label: "Make or change a route",
    line: "Routes are made and changed on the Routes page",
    button: "Open Routes",
  },
};

export function SettingsPage({ onOpenSysLogsPane }: { onOpenSysLogsPane?: () => void }) {
  const open = useUi((s) => s.openDialog === "settings");
  // Its tour waits for the first run to be over (the card's own steps first).
  useAutoTour("settings", open && !firstRunShowing());
  const target = useUi((s) => s.dialogTarget);
  const closeDialog = useUi((s) => s.closeDialog);
  const openDialogFor = useUi((s) => s.openDialogFor);
  const model = useSettingsModel(open);
  // Site traffic only in a --mindflock-dev shell: hidden from nav, deep links
  // and fallbacks alike otherwise.
  const sections = useMemo(() => liveSections(), []);
  const place = useMemo(() => landingPlace(target, sections), [target, sections]);
  const canonical = placeTarget(place);
  const section = place.kind === "section" ? sections.find((s) => s.id === place.section) : undefined;
  const drill = section && place.kind === "section" ? section.parts?.find((p) => p.drill && p.screen === place.sub) : undefined;

  // A retired screen key hands off to Intake; any other target is said in
  // the new form once it has landed (replacing the history entry).
  useEffect(() => {
    if (!open) return;
    const tab = target ? LEGACY_SCREEN_TABS[target] : undefined;
    if (tab) {
      openDialogFor("intake", tab);
      return;
    }
    rememberSettingsScreen(placeScreen(place, sections) || canonical);
    if (canonical !== target) showSettingsPlace(canonical);
  }, [open, target, canonical, place, sections, openDialogFor]);

  const go = (to: string) => {
    const tab = LEGACY_SCREEN_TABS[to];
    if (tab) return openDialogFor("intake", tab);
    const p = resolvePlace(to, sections);
    if (p) showSettingsPlace(placeTarget(p));
  };

  // A plain open (no place named) puts the caret in Search settings.
  const plain = useRef(false);
  const wasOpen = useRef(false);
  useEffect(() => {
    // The target this render opened with: the effect above may already have
    // said the landing place in the store.
    if (open && !wasOpen.current) plain.current = !target;
    wasOpen.current = open;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);
  useEffect(() => {
    if (!open || !plain.current || model.status === "loading") return;
    plain.current = false;
    document.getElementById("settings-search")?.focus({ preventScroll: true });
  }, [open, model.status]);

  // A new place starts at its top, or at the screen it names. Layout effect:
  // before a search pick's reveal (a timeout) scrolls to the control.
  const content = useRef<HTMLDivElement | null>(null);
  const panel = useRef<HTMLDivElement | null>(null);
  useLayoutEffect(() => {
    const el = content.current;
    if (!open || !el) return;
    const part = place.kind === "section" && place.sub && !drill ? el.querySelector<HTMLElement>('[data-part="' + place.sub + '"]') : null;
    if (part) part.scrollIntoView?.({ block: "start" });
    else el.scrollTop = 0;
  }, [open, canonical, drill, model.status, place]);

  // The Settings tour's step names the screen it shows.
  const tourStep = useUi((s) => (s.coachTour?.id === "settings" ? s.coachTour.step : -1));
  useEffect(() => {
    if (!open || tourStep < 0) return;
    const want = TOURS.settings.steps[tourStep]?.screen;
    if (want) go(want);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, tourStep]);

  if (!open) return null;

  const props: ScreenProps = {
    active: true,
    gotoScreen: go,
    onOpenSysLogsPane: () => {
      onOpenSysLogsPane?.();
      closeDialog();
    },
  };

  const openDoor = (d: SettingsDoor) => {
    if (d === "keyboard") openDialogFor("shortcuts");
    else if (d === "incoming") openDialogFor("intake");
    else {
      closeDialog();
      openRoutesView();
    }
  };
  // Where a registry row edited outside Settings opens (SectionRows).
  const surfaceDoors: Partial<Record<SettingDef["editor_surface"], SurfaceDoor>> = {
    incoming: { label: "Edit in Incoming", open: () => openDoor("incoming") },
    routes: { label: "Open Routes", open: () => openDoor("routes") },
    keyboard: { label: "Open the sheet", open: () => openDoor("keyboard") },
    layout: { label: "Customize…", open: () => openDialogFor("customize") },
    accounts: { label: "Open", open: () => go("accounts") },
    project: { label: "Open", open: () => go("projects-git") },
  };

  const part = (p: SettingsPart, head: boolean) => (
    <ScreenSection key={p.screen} screen={p.screen} title={p.title} head={head && !p.bare} props={props} />
  );

  let body: React.ReactNode;
  if (place.kind === "changed") body = <ChangedList go={go} sections={sections} />;
  else if (place.kind === "project") body = <ProjectPage repo={place.repo} go={go} />;
  else if (section && drill) {
    const def = screenDef(drill.screen);
    body = (
      <>
        <PageHead
          crumb={
            <>
              Settings ›{" "}
              <button type="button" className="set-page-crumb-link" onClick={() => go(section.id)}>
                {section.label}
              </button>
            </>
          }
          title={drill.title || def?.label || ""}
          lede={def?.lede}
        />
        {model.status === "ready" ? part(drill, false) : null}
      </>
    );
  } else if (section) {
    const stacked = stackedParts(section);
    const drills = (section.parts || []).filter((p) => p.drill);
    const first = stacked[0] ? screenDef(stacked[0].screen) : undefined;
    const tour = first && "tour" in first && stacked.length === 1 ? first.tour : undefined;
    body = (
      <>
        <PageHead
          crumb={"Settings › " + section.label}
          title={section.label}
          lede={section.lede}
          help={tour ? <TourButton tour={tour} /> : <TourButton tour="settings" />}
        />
        {section.door ? (
          <SectionRows
            section={section.id}
            doors={surfaceDoors}
            custom={section.id === "routes" ? ROUTE_ROWS : undefined}
            lead={
              <Card title={DOORS[section.door].card}>
                <Row id={"door-" + section.door} label={DOORS[section.door].label} help={DOORS[section.door].line}>
                  <Button size="sm" data-door={section.door} onClick={() => openDoor(section.door!)}>
                    {DOORS[section.door].button}
                  </Button>
                </Row>
              </Card>
            }
          />
        ) : model.status === "ready" ? (
          <>
            {stacked.map((p) => part(p, stacked.length > 1))}
            {drills.length ? (
              <div className="set-drills">
                {drills.map((p) => (
                  <button
                    type="button"
                    key={p.screen}
                    className="set-drill"
                    data-drill={p.screen}
                    onClick={() => go(section.id + "/" + p.screen)}
                  >
                    <span className="set-drill-text">
                      <span className="set-drill-title">{p.title || screenDef(p.screen)?.label}</span>
                      <span className="set-drill-sub">{screenDef(p.screen)?.lede}</span>
                    </span>
                    <Icon name="chev-r" size={14} />
                  </button>
                ))}
              </div>
            ) : null}
          </>
        ) : null}
      </>
    );
  }

  return (
    <SettingsCtx.Provider value={model}>
        <Modal
          id="settings-page"
          className="set-page"
          role="region"
          aria-labelledby="settings-title"
          closeOnBackdrop={false}
          onClose={closeDialog}
        >
          {/* The screens' own styles are scoped to #settings-panel (the
              dialog's card before Settings was a page); it lays out nothing
              now (display: contents) and only carries that scope. */}
          <div id="settings-panel" ref={panel}>
            {firstRunShowing() ? <HoldFocus panel={panel} /> : null}
          <SettingsNav
            sections={sections}
            place={place}
            go={go}
            open={open}
            onBack={closeDialog}
            onFinish={() => openDialogFor("setup")}
            onSearchPick={(key) => go(key)}
          />
          <div
            id="settings-screens"
            className="set-page-content"
            ref={content}
            data-place={canonical}
            onChangeCapture={(e) => noteTouched(e.target)}
            onBlurCapture={(e) => noteTouched(e.target)}
          >
            <div className="set-page-col">
              {body}
              {/* Until the settings document has loaded, fields would read
                  empty and switches off — values that aren't real. Say so
                  instead of showing them. */}
              {model.status === "loading" && place.kind === "section" && !section?.door && (
                <p className="set-hint" id="settings-load-state" role="status">
                  Loading settings…
                </p>
              )}
              {model.status === "error" && place.kind === "section" && !section?.door && (
                <p className="set-hint" id="settings-load-state" role="alert">
                  Couldn't read settings.{" "}
                  <button type="button" className="linklike" onClick={() => void model.reload()}>
                    Retry
                  </button>
                </p>
              )}
            </div>
          </div>
          </div>
        </Modal>
    </SettingsCtx.Provider>
  );
}

/** A project's own settings, from the per-project maps in settings.json
 * (the registry's Projects rows), each found by the repo's name as the map
 * keys it. Pure, for the test. */
export const PROJECT_MAPS: ReadonlyArray<{ group: string; field: string; label: string; help: string; door: "incoming" | "projects-git" | "" }> = [
  { group: "github", field: "repo_settings", label: "Pull requests", help: "Minimum age, whose comments to skip, the agent", door: "incoming" },
  { group: "github", field: "issue_repo_settings", label: "Issues", help: "Minimum age, whose issues to skip, the agent", door: "incoming" },
  { group: "repository", field: "verify_repo_settings", label: "Verify", help: "Environments, the wait after a deploy, notes", door: "incoming" },
  { group: "repository", field: "worktree_setup", label: "Worktree setup", help: "What runs in a new copy of this repo", door: "" },
];

/** The entry for `repo` in a per-project map, matched as typed or as
 * owner/name. */
export function projectEntry(map: unknown, repo: string): unknown {
  if (!map || typeof map !== "object") return undefined;
  const m = map as Record<string, unknown>;
  if (repo in m) return m[repo];
  const want = normalizeRepo(repo);
  const k = Object.keys(m).find((x) => normalizeRepo(x) === want);
  return k === undefined ? undefined : m[k];
}

/** A project's page (SPEC §9.3 PROJECTS): where its sessions start and what
 * it sets apart from your defaults today. How far work goes, its default
 * route, agent and where it runs join here as they gain per-project storage
 * (their own tickets). */
function ProjectPage({ repo, go }: { repo: string; go(to: string): void }) {
  const repos = useKnownRepos(true);
  const s = useSettings();
  const openDialogFor = useUi((x) => x.openDialogFor);
  const row = (repos.data || []).find((r) => r.repo === repo);
  const note = row ? usedNote(row) : "";
  const own = PROJECT_MAPS.map((m) => ({ m, v: projectEntry(s.get(m.group, m.field), repo) })).filter((x) => x.v !== undefined && x.v !== null);
  const branchOverride = projectEntry(s.get("repository", "repo_branches"), repo);
  const changed = own.length + (branchOverride ? 1 : 0);
  return (
    <>
      <PageHead
        crumb="Settings › Projects"
        title={repoName(repo)}
        lede="This project's own settings. Everything else comes from your defaults."
      />
      <Card title="Branches" sub={repo}>
        {row ? (
          <Row id="project-base" label="New sessions start from" help={note || undefined} chips={branchOverride ? ["Project: " + repoName(repo)] : undefined}>
            <span className="set-row-value">{usedLine(row)}</span>
          </Row>
        ) : (
          <Row label={repos.isLoading ? "Reading this project…" : "MindFlock has not seen this project on this computer."} />
        )}
        <Row label="Branches for each project" help="Set in Projects & git">
          <Button size="sm" variant="quiet" onClick={() => go("projects-git")}>
            Open Projects & git
          </Button>
        </Row>
      </Card>
      <Card title="Different from your defaults" sub={changed ? changed + (changed === 1 ? " setting" : " settings") : undefined}>
        {own.length ? (
          own.map(({ m }) => (
            <Row key={m.field} id={"project-" + m.field} label={m.label} help={m.help} chips={["Project: " + repoName(repo)]}>
              {m.door === "incoming" ? (
                <Button size="sm" variant="quiet" onClick={() => openDialogFor("intake")}>
                  Edit in Incoming
                </Button>
              ) : null}
            </Row>
          ))
        ) : (
          <Row label="Nothing else. This project uses your defaults." />
        )}
      </Card>
    </>
  );
}

/** Changed from default: every setting not at its default, with where it
 * is kept; each opens its section. */
function ChangedList({ go, sections }: { go(to: string): void; sections: readonly SettingsSectionDef[] }) {
  const q = useSettingsSchema(true);
  const schema = q.data;
  const list = schema ? changedSettings(schema) : [];
  return (
    <>
      <PageHead
        crumb="Settings"
        title="Changed from default"
        lede={
          schema
            ? list.length === 1
              ? "1 setting is not at its default."
              : list.length + " settings are not at their default."
            : "Settings that are not at their default."
        }
      />
      {q.isError ? (
        <p className="set-hint" role="alert">
          Couldn't read the list.{" "}
          <button type="button" className="linklike" onClick={() => void q.refetch()}>
            Retry
          </button>
        </p>
      ) : schema ? (
        <Card title="Settings">
          {list.length ? (
            list.map((d) => {
              const home = sections.some((s) => s.id === d.section);
              const chip = scopeChip(schema, d, true);
              return (
                <Row key={d.id} id={"changed-" + d.id} label={d.label} help={whereLine(schema, d)} chips={chip ? [chip] : undefined}>
                  {home ? (
                    <Button size="sm" variant="quiet" onClick={() => go(d.section)}>
                      Open
                    </Button>
                  ) : null}
                </Row>
              );
            })
          ) : (
            <Row label="Everything is at its default." />
          )}
        </Card>
      ) : (
        <p className="set-hint" role="status">
          Reading settings…
        </p>
      )}
    </>
  );
}
