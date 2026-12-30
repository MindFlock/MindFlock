/** Home's large view's slot in the grid (app.js): drawn by the lazy chunk
 * (HomeOverView), which is warmed long before the first press. */

import { usePagesChunk } from "../../lib/pagesChunk";
import { useHomeOver } from "./homeOpen";

export function HomeOver() {
  const open = useHomeOver();
  const pages = usePagesChunk(open);
  return open && pages ? <pages.HomeOverView /> : null;
}
