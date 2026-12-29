/** Where Home's row goes in the session list (in app.js). The row itself is
 * drawn by the lazy chunk once the app is idle; Home's open/closed choice is
 * kept from here, at once. */

import { useEffect, useState } from "react";
import { usePagesChunk } from "../../lib/pagesChunk";
import { useConfig } from "../../state/queries";
import { useHomeKeep } from "./homeOpen";

/** The same wait as the chunk's idle warming (lib/pagesChunk). */
const ROW_WAIT_MS = 2000;

/** The row's place, kept from the first paint: drawn late without it, the
 * row pushed every session down under the pointer two seconds in. */
export function HomeRowWait() {
  return <li className="home-row-wait" aria-hidden="true" />;
}

export function HomeRowSlot() {
  useHomeKeep();
  const guest = !!useConfig().data?.guest;
  const [want, setWant] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => setWant(true), ROW_WAIT_MS);
    return () => clearTimeout(t);
  }, []);
  const pages = usePagesChunk(want);
  if (guest) return null;
  return pages ? <pages.HomeRow /> : <HomeRowWait />;
}
