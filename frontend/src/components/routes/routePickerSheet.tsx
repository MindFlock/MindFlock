/** The route picker's part of the ui sheet (sheet.html → uiSheet.tsx): the
 * picker on the fixture routes, Ship it picked. A dev page section, not
 * bundled. `?open=route-more` opens its More list. */
import { useEffect, useState } from "react";
import { RoutePickerView } from "./RoutePicker";
import { PLANS, SHIP_IT } from "./routePickerFixtures";

export function RoutePickerSection({ open }: { open?: string | null }) {
  const [route, setRoute] = useState<string>(SHIP_IT.id);
  return (
    <section id="route-picker-sheet">
      <h2>Route picker</h2>
      <RoutePickerView value={route} onChange={setRoute} plans={PLANS} onNewRoute={() => {}} />
      {open === "route-more" ? <OpenMore /> : null}
    </section>
  );
}

/** Presses the section's More ▾ once it is on the page (for a screenshot). */
function OpenMore() {
  useEffect(() => {
    const t = window.setTimeout(() => document.querySelector<HTMLButtonElement>("#route-picker-sheet [aria-haspopup='listbox']")?.click(), 50);
    return () => window.clearTimeout(t);
  }, []);
  return null;
}
