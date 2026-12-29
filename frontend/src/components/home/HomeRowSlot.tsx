/** Where Home's row goes in the session list (in app.js). The row itself is
 * drawn by the lazy chunk once the app is idle; Home's open/closed choice is
 * kept from here, at once. */

import { useEffect, useState } from "react";
import { usePagesChunk } from "../../lib/pagesChunk";
import { useHomeKeep } from "./homeOpen";

/** The same wait as the chunk's idle warming (lib/pagesChunk). */
const ROW_WAIT_MS = 2000;

export function HomeRowSlot() {
  useHomeKeep();
  const [want, setWant] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => setWant(true), ROW_WAIT_MS);
    return () => clearTimeout(t);
  }, []);
  const pages = usePagesChunk(want);
  return pages ? <pages.HomeRow /> : null;
}
