/** Home's large view's slot in the grid (app.js): drawn by the lazy chunk
 * (HomeOverView), which is warmed long before the first press. */

import { usePagesChunk } from "../../lib/pagesChunk";
import { useConfig } from "../../state/queries";
import { useHomeOver } from "./homeOpen";

export function HomeOver() {
  const open = useHomeOver();
  const pages = usePagesChunk(open);
  // Open from the first paint (homeAtBoot): drawn once the config says this
  // is no guest's link.
  const config = useConfig().data;
  return open && pages && config && !config.guest ? <pages.HomeOverView /> : null;
}
