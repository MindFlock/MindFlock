/** About this page (SPEC §5.1, §10.3; T-181, OD-83): the right end of the
 * lower bar on every view — Terminals, Incoming, Routes, Needs you, Your
 * list and Reports. A small card with three lines (what the page is for,
 * its one rule that is not obvious, where its numbers come from) and "Read
 * more in the docs". On Terminals it also holds the legend: every row sign
 * with its word, the route dots, and the two percentages at the bottom right.
 *
 * The words are the words table's (`frontend/src/words/words.json` →
 * `pages`), so the card, the Help menu and docs/vocabulary.md say the same
 * sentences.
 *
 * It replaces the tours and opens ONLY when asked for: a click on the
 * button, Help › About this page, or an address the person followed
 * (`#<view>/about`, from a link: never on a reload, so an update's restart
 * never reopens it). Esc or a press outside closes it. At 1024 px the
 * button drops its words to the `help` icon first (FOLD.aboutWords) and
 * still opens the card. The guided tour finds it by `data-tour`. */

import { useEffect, useRef, type ReactNode } from "react";
import { Icon } from "../../icons";
import { useUi } from "../../state/store";
import { useNeedsYouPage } from "../../lib/todoHub";
import { openRoutesView, setView } from "../../lib/viewMode";
import { openReports } from "../reports/address";
import { openProjects } from "../projects/address";
import { STATES, STATE_IDS, PAGE_IDS, pageWords, type PageId } from "../../words";
import { FOLD, registerBarItem, type BarItemProps, type BarView } from "../bars/registry";
import { Popover } from "../ui/Popover";
import { Tooltip } from "../ui/Tooltip";
import { docsUrl, openInBrowser, useHelpUi } from "./helpUi";
import "../routes/progressLine.css";
import "./help.css";

export const ABOUT_ITEM_ID = "lower.about";
export const ABOUT_LABEL = "About this page";

/** The page the person is on, in the words table's ids. Your list is a
 * page of Needs you (the lower bar's middle), so it has a card of its own;
 * so is the Canvas on Routes (`canvas`: the sky is the view), which has its
 * own words (judge 7 newcomer 7: it showed Routes' text). */
export function pageOf(view: BarView, needsYouPage: string, canvas = false): PageId | null {
  if (view === "needs-you") return needsYouPage === "yours" ? "your-list" : "needs-you";
  if (view === "routes" && canvas) return "canvas";
  if (view === "terminals" || view === "incoming" || view === "routes" || view === "projects" || view === "reports") return view;
  return null;
}

/** `#<view>/about` → that page; anything else → null. */
export function parseAboutHash(hash: string): PageId | null {
  const m = /^#([a-z-]+)\/about$/.exec(hash || "");
  return m && (PAGE_IDS as readonly string[]).includes(m[1]) ? (m[1] as PageId) : null;
}

export function aboutHash(page: PageId): string {
  return "#" + page + "/about";
}

/** Go to the page an address names (before its card opens). */
function goTo(page: PageId): void {
  const ui = useUi.getState();
  if (page === "incoming") return ui.openDialogFor("intake");
  if (ui.openDialog === "intake") ui.closeDialog();
  if (page === "terminals") setView("grid");
  else if (page === "routes") openRoutesView();
  else if (page === "canvas") useUi.getState().showSky();
  else if (page === "projects") openProjects({ id: "" });
  else if (page === "reports") openReports();
  else if (page === "needs-you") ui.openDecisions({ target: "" });
  else if (page === "your-list") ui.openDecisions({ tab: "todo" });
}

/** The page was loaded from a link (typed, clicked, opened in a new tab),
 * not reloaded: an update restarts the app with a reload, and a card must
 * never come back by itself then. */
export function followedALink(nav: { type?: string } | undefined): boolean {
  return !!nav && nav.type === "navigate";
}

/** What an address does: a followed `#<view>/about` link opens that card
 * (and closing it goes back to `#<view>`); the same address found on a
 * reload only loses its "/about", and nothing opens. */
export function aboutFromAddress(hash: string, fromLink: boolean): { open: PageId | null; replace: string | null; back: string } {
  const p = parseAboutHash(hash);
  if (!p) return { open: null, replace: null, back: "" };
  const back = "#" + (p === "your-list" ? "needs-you" : p === "canvas" ? "routes/canvas" : p);
  return fromLink ? { open: p, replace: null, back } : { open: null, replace: back, back };
}

function replaceHash(hash: string): void {
  try {
    if (window.location.hash !== hash) window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search + hash);
  } catch {
    /* a sandboxed frame: the card still works */
  }
}

// ---- the card ------------------------------------------------------------------

/** The Terminals legend: the row signs, the route dots and the usage. */
export function TerminalsLegend() {
  const leg = pageWords("terminals").legend!;
  return (
    <div className="about-legend">
      <p className="about-legend-head">{leg.signs}</p>
      <ul className="about-signs">
        {STATE_IDS.map((id) => (
          <li key={id}>
            <Icon name={STATES[id].icon} size={14} />
            <span>{STATES[id].word}</span>
          </li>
        ))}
      </ul>
      <p className="about-legend-head">{leg.dots}</p>
      <ul className="about-dots">
        {leg.tones.map((t) => (
          <li key={t.tone}>
            <i className={"pl-dot pl-t-" + t.tone} aria-hidden="true" />
            <span>{t.word}</span>
          </li>
        ))}
      </ul>
      <p className="about-usage">{leg.usage}</p>
    </div>
  );
}

/** The card's body: three lines, and the legend on Terminals. */
export function AboutBody({ page }: { page: PageId }) {
  const w = pageWords(page);
  return (
    <div className="about-body" data-page={page}>
      <p className="about-line">{w.for}</p>
      <p className="about-line">{w.rule}</p>
      <p className="about-line about-numbers">{w.numbers}</p>
      {w.legend && <TerminalsLegend />}
    </div>
  );
}

// ---- the button (the lower bar's right end) -------------------------------------

export function AboutItem({ ctx, folded }: BarItemProps) {
  const needsYouPage = useNeedsYouPage();
  const canvas = useUi((s) => s.view === "sky");
  const page = pageOf(ctx.view, needsYouPage, canvas);
  const open = useHelpUi((s) => s.about);
  const ref = useRef<HTMLButtonElement>(null);
  const before = useRef<string>("");

  // An address the person followed: a link while the app is open, or the
  // link that opened it (never a reload).
  useEffect(() => {
    const take = (fromLink: boolean) => {
      const step = aboutFromAddress(window.location.hash, fromLink);
      if (step.replace) replaceHash(step.replace);
      if (!step.open) return;
      before.current = step.back;
      goTo(step.open);
      useHelpUi.getState().openAbout(step.open);
    };
    const nav = (performance.getEntriesByType?.("navigation")?.[0] as { type?: string } | undefined) ?? undefined;
    take(followedALink(nav));
    const onHash = () => take(true);
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  // While the card is open the address says so; closing puts it back.
  useEffect(() => {
    if (!open) return;
    if (!parseAboutHash(window.location.hash)) before.current = window.location.hash;
    replaceHash(aboutHash(open));
    return () => replaceHash(before.current);
  }, [open]);

  // Moving to another page puts the card away (it was about the other one).
  useEffect(() => {
    if (open && page && open !== page) useHelpUi.getState().closeAbout();
  }, [page]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!page) return null;
  const iconOnly = folded === "icon";
  const words = pageWords(page);
  return (
    <>
      <Tooltip label={ABOUT_LABEL + ": " + words.name} side="bottom">
        <button
          ref={ref}
          type="button"
          id="about-page-btn"
          data-tour="about-this-page"
          className={"mf-bar-btn" + (iconOnly ? " mf-bar-icononly" : "") + (open ? " is-active" : "")}
          aria-label={ABOUT_LABEL}
          aria-haspopup="dialog"
          aria-expanded={!!open}
          data-bar-item={ABOUT_ITEM_ID}
          onClick={() => (open ? useHelpUi.getState().closeAbout() : useHelpUi.getState().openAbout(page))}
        >
          <Icon name="help" size={14} />
          {!iconOnly && <span className="mf-bar-label">{ABOUT_LABEL}</span>}
        </button>
      </Tooltip>
      {open && (
        <Popover
          id="about-page-card"
          className="about-card"
          title={pageWords(open).name}
          anchor={{ ref }}
          side="bottom"
          align="end"
          width={open === "terminals" ? 360 : 320}
          onClose={() => useHelpUi.getState().closeAbout()}
          footer={[
            {
              id: "about-docs",
              label: "Read more in the docs",
              icon: "external",
              onSelect: () => openInBrowser(docsUrl(pageWords(open).docs)),
            },
          ]}
        >
          <AboutBody page={open} />
        </Popover>
      )}
    </>
  );
}

registerBarItem({
  id: ABOUT_ITEM_ID,
  bar: "lower",
  zone: "right",
  order: 100,
  label: ABOUT_LABEL,
  optional: true,
  render: AboutItem,
  foldAs: { step: FOLD.aboutWords, to: "icon" },
});

/** For a test or the ui sheet: the card's content without the floating. */
export function AboutCardPreview({ page }: { page: PageId }): ReactNode {
  return <AboutBody page={page} />;
}
