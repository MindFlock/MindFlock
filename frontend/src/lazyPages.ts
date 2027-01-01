/** The pages that load on first open (SPEC §16, "Lazy chunks"): ONE module,
 * so the bundler makes one chunk of them. Each door imports it with
 * `import("…/lazyPages")`; whichever opens first fetches the chunk, and the
 * rest then open at once.
 *
 * One chunk, not one per page: with two or more lazy entries the bundler
 * (Rolldown) moves every module they share with the app into extra common
 * files that every start loads, so app.js shrinks on paper while the first
 * screen loads just as much. With one, the shared modules stay in app.js.
 * So every runtime `import()` in the app loads this module and nothing else
 * (lazyChunk.test.ts): lib/hub.ts once loaded sessionActions that way, and
 * that alone kept a megabyte of shared modules out of app.js. */

export { SkyView } from "./components/flights/SkyView";
export { SettingsPage } from "./components/settings/SettingsPage";
export { CodeMap } from "./components/grid/CodeMapTab";
export { default as FirstRun } from "./components/firstrun/FirstRun";
export { ReportsPage } from "./components/reports/ReportsPage";
export { HomePane } from "./components/home/HomePane";
export { HomeRow } from "./components/home/HomeRow";
export { HomeOverView } from "./components/home/HomeOverView";
export { PastSessionDialog } from "./components/omnibox/PastSessionDialog";
export { NewSessionDialog } from "./components/dialogs/NewSessionDialog";
export { NewStart } from "./components/home/NewStart";
export { TidyView } from "./components/tidy/TidyView";
