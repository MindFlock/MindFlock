/** Routes › Saved: a route as a file (SPEC §12.2 R28; docs/flights.md
 * "Sharing a route"). The Canvas catalog has had Import and Export since 0.24
 * (flights/StopCatalog `RouteShare`); this is the same thing on the Saved
 * tab, with the 1.0 parts:
 *
 *   RouteMoreButton    the picked route's ⋯ in the editor's head: "Export to
 *                      a file" (the browser downloads one
 *                      `.mindflock-route.json`)
 *   importEntry        New route ▾'s "Import…" row
 *   ImportRoutesDialog pick a route file, or paste an https link to one; it
 *                      lists what it added (with what changed on the way in:
 *                      a schedule arrives paused) and what it skipped, and
 *                      "Open it" picks the first route it added
 *
 * The server does the work (`core/flight_share.py`, `POST
 * /api/flights/plans/import`): the same endpoint as the Canvas's Import, so a
 * paired phone's import goes through the same gate (`_import_safe`: a stop
 * that holds a saved secret is refused or masked there, never here). A file
 * exported by 0.24 is the same format (`mindflock_routes: 1`) and imports
 * as it is (tests/unit/test_route_import_024.py). */

import { useRef, useState } from "react";
import type { FlightPlan } from "../../lib/flights";
import { errMsg } from "../../lib/format";
import { downloadRoutes, importLines, importRouteFile, importRouteLink, isRouteLink, ROUTE_FILE_SUFFIX, type ImportResult } from "../../lib/routeFiles";
import { toast } from "../../lib/toast";
import { Button } from "../ui/Button";
import { Dialog } from "../ui/Dialog";
import { Field } from "../ui/Field";
import { Menu, useMenuTrigger, type MenuEntry, type MenuItem } from "../ui/Menu";
import "./routeActions.css";

/** Export saved routes to a file: the browser downloads it; the toast names
 * the file. */
export async function exportRoutes(ids: readonly string[]): Promise<void> {
  try {
    toast("Saved " + (await downloadRoutes(ids)) + ". Send it to whoever should have it.");
  } catch (e) {
    toast("Export failed: " + errMsg(e), { error: true });
  }
}

/** The picked route's ⋯ rows. */
export function routeMoreEntries(plan: Pick<FlightPlan, "id" | "name">, run: (ids: string[]) => void = (ids) => void exportRoutes(ids)): MenuEntry[] {
  return [{ id: "export", label: "Export to a file", icon: "send", detail: "to send it to someone", onSelect: () => run([plan.id]) }];
}

/** The ⋯ in the editor's head (a route's own menu). */
export function RouteMoreButton({ plan }: { plan: Pick<FlightPlan, "id" | "name"> }) {
  const m = useMenuTrigger();
  return (
    <>
      <Button variant="ghost" size="sm" icon="more" aria-label={"More about the route “" + plan.name + "”"} title="More: Export to a file" className="re-more" {...m.triggerProps} />
      {m.open && <Menu label={"Route: " + plan.name} entries={routeMoreEntries(plan)} {...m.menuProps} align="end" />}
    </>
  );
}

/** New route ▾ › "Import…". */
export function importEntry(onImport: () => void): MenuItem {
  return { id: "import", label: "Import…", icon: "folder", detail: "a route file", onSelect: onImport };
}

/** What the dialog says after an import, and the first route it added. */
export function importOutcome(res: ImportResult): { lines: Array<{ text: string; error?: boolean }>; first: string } {
  return { lines: importLines(res), first: res.plans[0]?.id || "" };
}

export type ImportRoutesDialogProps = {
  onCancel(): void;
  /** Pick a route it added (the first one). */
  onOpen(id: string): void;
  /** For tests: the lines as if an import had run. */
  initialLines?: Array<{ text: string; error?: boolean }>;
  initialFirst?: string;
};

/** Import routes: a file, or a link to one. The dialog stays open after an
 * import to say what happened; its verb turns into "Open it". */
export function ImportRoutesDialog({ onCancel, onOpen, initialLines, initialFirst = "" }: ImportRoutesDialogProps) {
  const [link, setLink] = useState("");
  const [busy, setBusy] = useState(false);
  const [lines, setLines] = useState<Array<{ text: string; error?: boolean }>>(initialLines || []);
  const [first, setFirst] = useState(initialFirst);
  const fileRef = useRef<HTMLInputElement>(null);

  const run = async (go: () => Promise<ImportResult>) => {
    setBusy(true);
    setLines([]);
    try {
      const out = importOutcome(await go());
      setLines(out.lines);
      setFirst(out.first);
      setLink("");
    } catch (e) {
      setLines([{ text: errMsg(e), error: true }]);
    } finally {
      setBusy(false);
    }
  };
  const fromLink = () => {
    if (isRouteLink(link)) void run(() => importRouteLink(link));
    else setLines([{ text: "A route link starts with https://", error: true }]);
  };

  const verb = first
    ? { label: "Open it", onRun: () => onOpen(first) }
    : { label: busy ? "Importing…" : "Import", onRun: fromLink, disabled: busy || !link.trim() };
  return (
    <Dialog
      size="M"
      title="Import routes"
      purpose="Adds the routes of a file somebody sent you. Nothing starts by itself."
      onCancel={onCancel}
      cancelLabel={first ? "Done" : undefined}
      verb={verb}
      className="re-import"
    >
      <input
        ref={fileRef}
        type="file"
        hidden
        accept={ROUTE_FILE_SUFFIX + ",.json,application/json"}
        onChange={(e) => {
          const f = e.target.files?.[0];
          e.target.value = "";
          if (f) void run(() => importRouteFile(f));
        }}
      />
      <div className="re-import-row">
        <Button icon="folder" disabled={busy} onClick={() => fileRef.current?.click()}>
          Choose a file…
        </Button>
        <span className="re-import-or">or</span>
        <Field
          className="re-import-link"
          type="url"
          label="A link to a route file"
          placeholder="Paste a link to one (https://…)"
          autoComplete="off"
          spellCheck={false}
          value={link}
          disabled={busy}
          onChange={setLink}
        />
      </div>
      {lines.length > 0 && (
        <ul className="re-import-lines" role="status">
          {lines.map((l, j) => (
            <li key={j} className={l.error ? "re-import-error" : ""}>
              {l.text}
            </li>
          ))}
        </ul>
      )}
    </Dialog>
  );
}
