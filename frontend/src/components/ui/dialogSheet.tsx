/** The ui sheet for the dialog family (dialog-sheet.html): a button for each
 * of ui/Dialog S/M/L, ui/Confirm, ui/Toast and ui/Sheet, a stand-in bell that
 * counts the toasts that did not fit, and a log line saying what the last
 * dialog did. A dev page, not part of the bundle. */
import { useEffect, useState, useSyncExternalStore } from "react";
import { createRoot } from "react-dom/client";
import "../../styles/index.css";
import { Icon } from "../../icons";
import { Button, btnClass } from "./Button";
import { Confirm } from "./Confirm";
import { Dialog, type DialogSize } from "./Dialog";
import { Sheet } from "./Sheet";
import { createToastStore, ToastStack } from "./Toast";

const store = createToastStore();
type Open = null | "s" | "m" | "l" | "confirm" | "keep" | "sheet";

const CSS = `
  #sheet { width: 100%; }
  body { margin: 0; background: var(--bg); color: var(--text); font: var(--fs-md)/1.4 Inter, system-ui, sans-serif; }
  .uis { width: 100%; box-sizing: border-box; padding: var(--s5) var(--s6); display: grid; gap: var(--s5); max-width: 900px; }
  .uis h1 { font-size: var(--fs-xl); font-weight: 600; margin: 0; }
  .uis h2 { font-size: var(--fs-micro); font-weight: 500; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; margin: 0 0 var(--s2); }
  .uis-row { display: flex; flex-wrap: wrap; gap: var(--s2); align-items: center; }
  .uis-bell { display: inline-flex; align-items: center; gap: var(--s1); color: var(--muted); }
  .uis-log { font: var(--fs-sm)/1.55 "JetBrains Mono", ui-monospace, monospace; color: var(--muted); }
  .uis-field { display: grid; gap: var(--s1); }
  .uis-field input { height: var(--field-h); box-sizing: border-box; padding: 0 var(--s2); border-radius: var(--r6); border: 1px solid var(--border); background: var(--bg); color: var(--text); font: inherit; }
  .uis-rows { display: grid; }
  .uis-rows .btn { height: var(--row-h); justify-content: flex-start; }
`;

function Page() {
  const q = new URLSearchParams(location.search);
  const [open, setOpen] = useState<Open>((q.get("open") as Open) || null);
  const [log, setLog] = useState("Nothing yet.");
  const folded = useSyncExternalStore(store.subscribe, store.folded);
  const [light, setLight] = useState(q.get("theme") === "light");

  useEffect(() => {
    document.documentElement.classList.toggle("light", light);
  }, [light]);
  useEffect(() => {
    if (q.get("open") === "toasts") fourToasts();
    // Once, on load.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const close = (what: string) => () => {
    setLog(what);
    setOpen(null);
  };

  function fourToasts() {
    store.show({ title: "Closed api-auth", message: "Its branch stays. Recently closed can reopen it.", action: { label: "Undo", onRun: () => setLog("Undo") } });
    store.show({ title: "Sent to csv-export" });
    store.show({ icon: "st-failed", title: "Push failed", message: "The remote refused feat/password-reset.", action: { label: "Open", onRun: () => setLog("Open") } });
    store.show({ title: "Saved as an idea" });
  }

  const dlg = (size: DialogSize) => (
    <Dialog
      size={size}
      title="Rename the session"
      purpose="The tile and the sidebar show the new name. The branch keeps its own."
      onCancel={close("Cancelled")}
      quiet={{ label: "More options", onClick: () => setLog("More options") }}
      verb={{
        label: "Rename",
        onRun: () => {
          close("Ran the verb: Rename")();
          store.show({ title: "Renamed api-auth" });
        },
      }}
    >
      <label className="uis-field">
        <span>Name</span>
        <input defaultValue="api-auth" />
      </label>
    </Dialog>
  );

  return (
    <>
      <style>{CSS}</style>
      <div className="uis">
        <h1>Dialogs, toasts and the phone sheet</h1>
        <div>
          <h2>Dialog</h2>
          <div className="uis-row">
            <Button id="open-s" onClick={() => setOpen("s")}>S dialog</Button>
            <Button id="open-m" onClick={() => setOpen("m")}>M dialog</Button>
            <Button id="open-l" onClick={() => setOpen("l")}>L dialog</Button>
          </div>
        </div>
        <div>
          <h2>Confirm</h2>
          <div className="uis-row">
            <Button id="open-confirm" onClick={() => setOpen("confirm")}>Close api-auth…</Button>
            <Button id="open-keep" onClick={() => setOpen("keep")}>Send back csv-export…</Button>
          </div>
        </div>
        <div>
          <h2>Toast</h2>
          <div className="uis-row">
            <Button id="toast-one" onClick={() => store.show({ title: "Started csv-export", message: "On its own branch." })}>One toast</Button>
            <Button id="toast-four" onClick={fourToasts}>Four in a row</Button>
            <span className="uis-bell" id="bell" aria-label={`Bell: ${folded.length} folded`}>
              <Icon name="bell" size={16} /> <span id="bell-count">{folded.length}</span> in the bell
            </span>
            <Button variant="ghost" onClick={() => store.clearFolded()}>Empty the bell</Button>
          </div>
        </div>
        <div>
          <h2>Phone sheet</h2>
          <div className="uis-row">
            <Button id="open-sheet" onClick={() => setOpen("sheet")}>Open the sheet</Button>
          </div>
        </div>
        <div>
          <h2>Theme</h2>
          <div className="uis-row">
            <Button onClick={() => setLight(!light)}>{light ? "Dark" : "Light"}</Button>
          </div>
        </div>
        <div className="uis-log" id="log" aria-live="polite">
          {log}
        </div>
      </div>

      {open === "s" || open === "m" || open === "l" ? dlg(open.toUpperCase() as DialogSize) : null}
      {open === "confirm" ? (
        <Confirm
          title="Close api-auth?"
          body="The branch and its 3 commits stay on disk. Recently closed can reopen it."
          verb="Close session"
          destructive
          onConfirm={close("Ran the verb: Close session")}
          onCancel={close("Kept it")}
        />
      ) : null}
      {open === "keep" ? (
        <Confirm
          title="Send csv-export back to its agent?"
          body="Its work stays on the branch, and the agent gets your note. You can answer again from Needs you."
          verb="Send back"
          onConfirm={close("Ran the verb: Send back")}
          onCancel={close("Kept it")}
        />
      ) : null}
      {open === "sheet" ? (
        <Sheet title="api-auth" onClose={close("Closed the sheet")}>
          <div className="uis-rows">
            <button className={btnClass("ghost")} onClick={close("Rename")}>Rename</button>
            <button className={btnClass("ghost")} onClick={close("Pause")}>Pause</button>
            <button className={btnClass("ghost")} onClick={close("Open the PR")}>Open the PR</button>
          </div>
        </Sheet>
      ) : null}
      <ToastStack store={store} />
    </>
  );
}

createRoot(document.getElementById("sheet")!).render(<Page />);
