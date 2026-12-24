/** The ui sheet (sheet.html): the ui/ components on the real tokens, one
 * theme per page (?theme=light). A dev page, not part of the bundle.
 *
 * Floating surfaces (T-005): a session menu with a head, groups, a submenu,
 * a checked row, a row dimmed with its reason and a red last row; a context
 * menu; a menu opened in the window's bottom-right corner (it flips); a bar
 * pill's popover; icon buttons with tooltips. `?open=…` opens one on load
 * for a screenshot. Later ui tickets add their own sections.
 *
 * The form kit (T-007): Button, Segment, Switch, Chip, Field, Kbd, Empty,
 * Card with Rows and a More options fold, Picker and ChipPicker.
 * `?density=compact` draws it in Compact; `?open=picker&q=cod` opens the
 * agent Picker with a search typed; `?open=more` opens the ChipPicker's
 * More list; a link to `#sessions-env` (on the page) lands in the fold.
 *
 * The entry is uiSheet.tsx, not sheet.tsx: on a case-insensitive disk
 * sheet.tsx and ui/Sheet.tsx are one file. */
import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { Icon } from "../../icons";
import { ContextMenu, Menu, useContextMenu, useMenuTrigger, type MenuEntry, type MenuHead } from "./Menu";
import { Popover, usePopoverTrigger } from "./Popover";
import { btnClass } from "./Button";
import { Tooltip } from "./Tooltip";
import { FormKit } from "./sheet/formKit";
import { RoutePickerSection } from "../routes/routePickerSheet";
import { WorkBoxSection } from "../work/workBoxSheet";
import "../../styles/tokens.css";
import "../../styles/base.css";
import "../../styles/system.css";

const params = new URLSearchParams(location.search);
const light = params.get("theme") === "light";
if (light) document.documentElement.classList.add("light");
const OPEN = params.get("open") ?? "";
const compact = params.get("density") === "compact";
if (compact) document.documentElement.dataset.density = "compact";

const CSS = `
  body { margin: 0; display: block; height: auto; min-height: 100vh; overflow: auto; background: var(--bg); color: var(--text); font: var(--fs-md)/var(--lh) Inter, system-ui, sans-serif; }
  .sheet { padding: var(--s4) var(--s5); display: grid; gap: var(--s5); max-width: 920px; }
  .sheet h1 { font-size: var(--fs-lg); font-weight: 600; margin: 0; }
  .sheet h1 span { color: var(--muted); font-weight: 400; }
  .sheet h2 { font-size: var(--fs-micro); font-weight: 500; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; margin: 0 0 var(--s2); }
  .row { display: flex; gap: var(--s2); align-items: center; flex-wrap: wrap; }
  .btn.pill { gap: var(--s1); background: var(--panel-2); color: var(--text); font-size: var(--fs-micro); }
  .btn.icon-btn { width: var(--button-h); padding: 0; }
  .target:focus-visible { outline: none; box-shadow: var(--focus-ring); }
  .target { height: 96px; border: 1px dashed var(--border); border-radius: var(--r8); display: grid; place-items: center; color: var(--muted); background: var(--panel); }
  .corner { position: fixed; right: var(--s2); bottom: var(--s2); }
  .said { color: var(--muted); font-size: var(--fs-sm); min-height: 1.4em; }
  .mono { width: 16px; height: 16px; border-radius: 4.5px; display: inline-grid; place-items: center; background: var(--panel-2); color: var(--text); font-size: 10px; font-weight: 600; }
  .meter { display: grid; grid-template-columns: 70px 1fr auto; gap: var(--s2); align-items: center; font-size: var(--fs-sm); }
  .meter .bar { height: 6px; border-radius: 3px; background: var(--press); overflow: hidden; }
  .meter .bar b { display: block; height: 100%; background: var(--muted); }
`;

const HEAD: MenuHead = {
  logo: <span className="mono">C</span>,
  title: "api-auth",
  sub: "api-auth · feat/password-reset · Claude Code",
};

function sessionEntries(say: (s: string) => void, pinned: boolean, setPinned: (v: boolean) => void): MenuEntry[] {
  return [
    { label: "Open terminal", icon: "terminal", shortcut: "Enter", onSelect: () => say("Open terminal") },
    { label: "Rename", icon: "edit", shortcut: "F2", onSelect: () => say("Rename") },
    { label: "Copy branch name", icon: "copy", detail: "feat/password-reset", onSelect: () => say("Copy branch name") },
    { kind: "group", label: "Ship" },
    { label: "Push", icon: "push", onSelect: () => say("Push") },
    { label: "Open the PR", icon: "pr", disabled: "no PR yet", onSelect: () => say("Open the PR") },
    {
      label: "Move to",
      icon: "k-move",
      submenu: [
        { label: "This Mac", icon: "device", checked: true, onSelect: () => say("Move to This Mac") },
        { label: "Studio", icon: "device", onSelect: () => say("Move to Studio") },
        { label: "Laptop", icon: "device", disabled: "offline", onSelect: () => say("Move to Laptop") },
      ],
    },
    { kind: "group" },
    { label: "Pin to Favorites", icon: "pin", checked: pinned, keepOpen: true, onSelect: () => setPinned(!pinned) },
    { label: "Restart", icon: "restart", shortcut: "⌘R", onSelect: () => say("Restart") },
    { label: "Close session", icon: "trash", danger: true, onSelect: () => say("Close session (opens a Confirm)") },
  ];
}

/** Presses keys on whatever has focus, the way a person would. */
function press(...keys: string[]) {
  for (const key of keys) {
    const t = document.activeElement ?? document.body;
    t.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
  }
}

function UiSheet() {
  const [said, setSaid] = useState("");
  const [pinned, setPinned] = useState(true);
  const say = (s: string) => setSaid("Picked: " + s);
  const entries = sessionEntries(say, pinned, setPinned);

  const menu = useMenuTrigger();
  const corner = useMenuTrigger();
  const ctx = useContextMenu<HTMLDivElement>();
  const pop = usePopoverTrigger();

  useEffect(() => {
    const at = (sel: string) => document.querySelector<HTMLElement>(sel);
    const go = () => {
      if (OPEN === "menu" || OPEN === "sub") {
        at("#menu-trigger")?.focus();
        at("#menu-trigger")?.click();
        if (OPEN === "sub") setTimeout(() => press("m", "ArrowRight"), 50);
      } else if (OPEN === "corner") {
        at("#corner-trigger")?.focus();
        at("#corner-trigger")?.click();
      } else if (OPEN === "context") {
        const t = at("#ctx-target")!;
        const r = t.getBoundingClientRect();
        t.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true, clientX: r.left + r.width - 40, clientY: r.top + 24 }));
      } else if (OPEN === "popover") {
        at("#pop-trigger")?.focus();
        at("#pop-trigger")?.click();
      }
    };
    if (OPEN) setTimeout(go, 50);
  }, []);

  return (
    <>
      <style>{CSS}</style>
      <main className="sheet">
        <h1>
          ui sheet <span>· floating surfaces and the form kit · {light ? "light" : "dark"} · {compact ? "compact" : "comfortable"}</span>
        </h1>

        <section>
          <h2>Menu</h2>
          <div className="row">
            <button id="menu-trigger" className={btnClass("secondary")} {...menu.triggerProps}>
              api-auth <Icon name="more" size={14} />
            </button>
            <span className="said" role="status" aria-live="polite">
              {said}
            </span>
          </div>
          {menu.open && <Menu {...menu.menuProps} label="Session" head={HEAD} entries={entries} />}
        </section>

        <section>
          <h2>Context menu</h2>
          <div id="ctx-target" className="target" tabIndex={0} {...ctx.targetProps}>
            Right-click here, or focus it and press Shift+F10
          </div>
          {ctx.at && <ContextMenu at={ctx.at} onClose={ctx.close} label="Session" entries={entries} />}
        </section>

        <section>
          <h2>Popover from a bar pill</h2>
          <div className="row">
            <button id="pop-trigger" className={btnClass("ghost", "sm") + " pill"} {...pop.triggerProps}>
              <Icon name="account" size={12} /> 42%
            </button>
          </div>
          {pop.open && (
            <Popover
              {...pop.popoverProps}
              title="Usage"
              status="updated 2 min ago"
              action={{ icon: "restart", label: "Refresh", onClick: () => say("Refresh") }}
              footer={[
                { label: "Accounts & limits", icon: "account", onSelect: () => say("Accounts & limits") },
                { label: "Open Settings", icon: "gear", onSelect: () => say("Open Settings") },
              ]}
            >
              <div className="meter">
                <span>5 hours</span>
                <span className="bar">
                  <b style={{ width: "42%" }} />
                </span>
                <span>42%</span>
              </div>
              <div className="meter" style={{ marginTop: 8 }}>
                <span>Week</span>
                <span className="bar">
                  <b style={{ width: "18%" }} />
                </span>
                <span>18%</span>
              </div>
            </Popover>
          )}
        </section>

        <section>
          <h2>Tooltips</h2>
          <div className="row">
            <Tooltip label="Close" kbd="Esc" open={OPEN === "tooltip" ? true : undefined}>
              <button id="tip-close" className={btnClass("ghost") + " icon-btn"} aria-label="Close">
                <Icon name="x" />
              </button>
            </Tooltip>
            <Tooltip label="Find" kbd="⌘K">
              <button className={btnClass("ghost") + " icon-btn"} aria-label="Find">
                <Icon name="search" />
              </button>
            </Tooltip>
            <Tooltip label="More actions">
              <button className={btnClass("ghost") + " icon-btn"} aria-label="More actions">
                <Icon name="more" />
              </button>
            </Tooltip>
          </div>
        </section>
        <FormKit open={OPEN} query={params.get("q") ?? ""} />
        <RoutePickerSection open={OPEN} />
        <WorkBoxSection open={OPEN} />
      </main>

      <button id="corner-trigger" className={btnClass("secondary") + " corner"} {...corner.triggerProps}>
        Near the corner <Icon name="chev-u" size={14} />
      </button>
      {corner.open && <Menu {...corner.menuProps} label="Session" head={HEAD} entries={entries} />}
    </>
  );
}

createRoot(document.getElementById("sheet")!).render(<UiSheet />);
