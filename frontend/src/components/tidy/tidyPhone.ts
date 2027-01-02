/** Left over's words for the phone page: the pieces of ./tidyModel the
 * phone's Left over sheet says (backend/web/static/mobile-leftovers.js), so
 * the phone and the desktop say one thing. `backend/web/static/
 * mobile-tidy-words.js` is this file bundled as a classic script
 * (window.MindFlockTidyWords), generated from here (in frontend/) with
 * vite's own bundler, then given its banner:
 *
 *   node scripts/build-tidy-words.mjs
 *
 * tests/unit/test_mobile_leftovers.py rebuilds it and fails on a stale
 * twin, and runs the twin's words against the desktop's under node. */

export {
  heldLine,
  emptyBody,
  emptiedLine,
  putBackLine,
  othersText,
  reopenHere,
  startHere,
  START_HERE,
  HELD_EMPTY,
  seenOf,
} from "./tidyModel";
export { humanSize, relTime } from "../../lib/format";
