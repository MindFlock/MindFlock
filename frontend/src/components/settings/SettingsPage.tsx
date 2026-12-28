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
 * the other (New work and Routes & checks have theirs since T-071:
 * NewWork.tsx, RoutesChecks.tsx). Every section is always in the nav; there is no basic
 * mode (SPEC §9.1). */

import { useEffect, useLayoutEffect, useMemo, useRef, type RefObject } from "react";
import { DEFAULT_SETTINGS_SCREEN, showSettingsPlace } from "../../lib/openSettings";
import { lastSettingsScreen, rememberSettingsScreen } from "../../lib/settingsLastScreen";
import { changedSettings } from "../../lib/settingsSchema";
import { pageShown, useUi } from "../../state/store";
import { Modal } from "../Modal";
import { LEGACY_SCREEN_TABS } from "../intake/IntakeDialog";
import { useModalFocus } from "../ui/Dialog";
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
  type SettingsPart,
  type SettingsPlace,
  type SettingsSectionDef,
} from "./SettingsDialog";
import { repoName, SettingsNav, useSettingsSchema } from "./SettingsNav";
import { noteTouched } from "./savedCue";
import { SettingsCtx, useSettingsModel } from "./useSettings";
import { ProjectScreen } from "./screens/Project";
import { ChangedScreen, changedTitle } from "./screens/Changed";
import { rowExtras } from "./kit/ScopeChip";
import { RowExtrasContext } from "../ui/Row";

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
    <div className="set-page-head">
      <div className="set-page-crumb">{crumb}</div>
      <div className="set-page-title-row">
        <h1 className="set-page-title" id="settings-title">
          {title}
        </h1>
        {help}
      </div>
      {lede ? <p className="set-page-lede">{lede}</p> : null}
    </div>
  );
}

export function SettingsPage({ onOpenSysLogsPane }: { onOpenSysLogsPane?: () => void }) {
  // Open, or standing under a dialog opened over it (store pageUnder).
  const open = useUi((s) => pageShown(s)?.name === "settings");
  // A dialog stands over it: it draws under that dialog (SettingsDialog.css).
  const under = useUi((s) => s.openDialog !== "settings");
  const target = useUi((s) => {
    const p = pageShown(s);
    return p?.name === "settings" ? p.target : null;
  });
  const closeDialog = useUi((s) => s.closeDialog);
  const openDialogFor = useUi((s) => s.openDialogFor);
  const model = useSettingsModel(open);
  // Every row with a registry key: its chips and ⋯ Copy key (kit/ScopeChip).
  const schemaForRows = useSettingsSchema(open).data;
  const extras = useMemo(() => (schemaForRows ? rowExtras(schemaForRows) : null), [schemaForRows]);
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

  if (!open) return null;

  const props: ScreenProps = {
    active: true,
    gotoScreen: go,
    onOpenSysLogsPane: () => {
      onOpenSysLogsPane?.();
      closeDialog();
    },
  };

  const part = (p: SettingsPart, head: boolean) => (
    <ScreenSection key={p.screen} screen={p.screen} title={p.title} head={head && !p.bare} props={props} />
  );

  let body: React.ReactNode;
  if (place.kind === "changed") body = <ChangedPage sections={sections} />;
  else if (place.kind === "project") body = <ProjectPage repo={place.repo} />;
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
    body = (
      <>
        <PageHead
          crumb={"Settings › " + section.label}
          title={section.label}
          lede={section.lede}
        />
        {model.status === "ready" ? (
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
      <RowExtrasContext.Provider value={extras}>
        {/* The region's name is its own, never a section's: a section's title
            can be another page's name ("Incoming"), and two regions must not
            share one (SPEC §15.1). The section is the h1 inside. */}
        <Modal
          id="settings-page"
          className={"set-page" + (under ? " is-under" : "")}
          role="region"
          aria-label="Settings"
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
              {model.status === "loading" && place.kind === "section" && (
                <p className="set-hint" id="settings-load-state" role="status">
                  Loading settings…
                </p>
              )}
              {model.status === "error" && place.kind === "section" && (
                <p className="set-hint" id="settings-load-state" role="alert">
                  Couldn't read settings.{" "}
                  <button type="button" className="linklike" onClick={() => void model.reload()}>
                    Try again
                  </button>
                </p>
              )}
            </div>
          </div>
          </div>
        </Modal>
      </RowExtrasContext.Provider>
    </SettingsCtx.Provider>
  );
}

/** A project's page (SPEC §9.3 PROJECTS): its head, then its cards
 * (screens/Project.tsx). */
function ProjectPage({ repo }: { repo: string }) {
  return (
    <>
      <PageHead
        crumb="Settings › Projects"
        title={repoName(repo)}
        lede="This project's own settings. Everything else comes from your defaults."
      />
      <ProjectScreen repo={repo} />
    </>
  );
}

/** Changed from default (screens/Changed.tsx): its head counts the rows
 * below, the same number as the nav. */
function ChangedPage({ sections }: { sections: readonly SettingsSectionDef[] }) {
  const q = useSettingsSchema(true);
  const schema = q.data;
  const n = schema ? changedSettings(schema).length : null;
  return (
    <>
      <PageHead
        crumb="Settings"
        title={changedTitle(n)}
        lede={
          n === null
            ? "Settings that are not at their default."
            : n === 1
              ? "1 setting is not at its default. Reset puts it back, with Undo."
              : n + " settings are not at their default. Reset puts one back, with Undo."
        }
      />
      {q.isError ? (
        <p className="set-hint" role="alert">
          Couldn't read the list.{" "}
          <button type="button" className="linklike" onClick={() => void q.refetch()}>
            Try again
          </button>
        </p>
      ) : schema ? (
        <ChangedScreen schema={schema} sections={sections} />
      ) : (
        <p className="set-hint" role="status">
          Reading settings…
        </p>
      )}
    </>
  );
}
