/* The logo's tooltip and the Help menu's What's new carry the RUNNING
 * ENGINE's version (GET /api/doctor), not the
 * desktop shell's: this frontend ships inside the engine wheel, so that string
 * is the provenance of the UI you're looking at and of the sessions behind it.
 * When the shell is a different release the drift toast (electron/main.js) says
 * so explicitly — this only has to answer "what am I running". Read from the
 * shared doctor query (cached, so a remount doesn't flash an empty slot).
 *
 * A source tree with no installed dist reports "0+unknown" (see
 * backend/__init__.py). Show nothing rather than a fake-looking version — such
 * a run is a dev shell, which the -DEV badge marks. */
export function engineVersion(raw: string | undefined): string {
  const v = (raw || "").trim();
  return !v || !/^\d/.test(v) || v.startsWith("0+") ? "" : v;
}
