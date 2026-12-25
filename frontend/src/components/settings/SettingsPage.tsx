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
 * The section's own content is today's screens (SettingsDialog.tsx SCREENS);
 * their new layout is T-061's. */

import { useEffect, useLayoutEffect, useMemo, useRef, useState, type RefObject } from "react";
import { DEFAULT_SETTINGS_SCREEN, showSettingsPlace } from "../../lib/openSettings";
import { lastSettingsScreen, rememberSettingsScreen } from "../../lib/settingsLastScreen";
import { openRoutesView } from "../../lib/viewMode";
import { usedLine, usedNote } from "../../lib/repoBranches";
import { changedSettings, scopeChip, whereLine } from "../../lib/settingsSchema";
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
import { readAdvancedMode, SettingsModeCtx } from "./settingsMode";
import { SettingsCtx, useSettingsModel } from "./useSettings";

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

/** The doors of the sections whose controls live elsewhere today. */
const DOORS: Record<SettingsDoor, { card: string; line: string; button: string }> = {
  keyboard: {
    card: "Shortcuts",
    line: "Every shortcut is listed in the shortcut sheet. Click one there to change it.",
    button: "Open keyboard shortcuts",
  },
  incoming: {
    card: "Where new work comes from",
    line: "Ticket sources, pull requests, issues and the schedule are set in Incoming.",
    button: "Open Incoming",
  },
  routes: {
    card: "Routes",
    line: "Routes are made and changed on the Routes page.",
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

  // Folds start open in advanced mode (settingsMode.tsx, until T-061 retires
  // it). A search pick into a fold opens folds for this visit only.
  const [advanced, setAdvanced] = useState(readAdvancedMode);
  useEffect(() => {
    if (open) setAdvanced(readAdvancedMode());
  }, [open]);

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

  const part = (p: SettingsPart, head: boolean) => (
    <ScreenSection key={p.screen} screen={p.screen} title={p.title} head={head} props={props} />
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
          <Card title={DOORS[section.door].card}>
            <Row label={DOORS[section.door].line}>
              <Button size="sm" onClick={() => openDoor(section.door!)}>
                {DOORS[section.door].button}
              </Button>
            </Row>
          </Card>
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
      <SettingsModeCtx.Provider value={advanced}>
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
            onSearchPick={(key, adv) => {
              if (adv) setAdvanced(true);
              go(key);
            }}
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
      </SettingsModeCtx.Provider>
    </SettingsCtx.Provider>
  );
}

/** A project's page: what MindFlock uses for it today. Its own settings
 * (default route, how far work goes, where it runs) join here as they gain
 * per-project storage. */
function ProjectPage({ repo, go }: { repo: string; go(to: string): void }) {
  const repos = useKnownRepos(true);
  const row = (repos.data || []).find((r) => r.repo === repo);
  const note = row ? usedNote(row) : "";
  return (
    <>
      <PageHead
        crumb="Settings › Projects"
        title={repoName(repo)}
        lede="This project's own settings. Everything else comes from your defaults."
      />
      <Card title="Branches" sub={repo}>
        {row ? (
          <Row label="New sessions start from" help={note || undefined}>
            <span className="set-page-value">{usedLine(row)}</span>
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
