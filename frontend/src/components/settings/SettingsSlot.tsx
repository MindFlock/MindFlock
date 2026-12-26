/** Settings as the app mounts it: nothing until it is first opened, then the
 * page itself (./SettingsPage), fetched with the other pages that load on
 * first open (lazyPages.ts, SPEC §16). Once opened it stays mounted, closed
 * or not, as it always was: the page draws nothing while closed. */

import { lazy, Suspense, useEffect, useState } from "react";
import { useUi } from "../../state/store";

const LazySettingsPage = lazy(() => import("../../lazyPages").then((m) => ({ default: m.SettingsPage })));

export function SettingsSlot(props: { onOpenSysLogsPane?: () => void }) {
  const open = useUi((s) => s.openDialog === "settings");
  const [ever, setEver] = useState(open);
  useEffect(() => {
    if (open) setEver(true);
  }, [open]);
  if (!open && !ever) return null;
  return (
    <Suspense fallback={null}>
      <LazySettingsPage {...props} />
    </Suspense>
  );
}
