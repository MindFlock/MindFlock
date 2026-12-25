/** The sidebar foot's "? Help": one button, one menu, where Linear, Notion
 * and Figma keep theirs — bottom left. In this order:
 *
 *   Ask how something works…  a question about the app, answered from its
 *                       docs with pointers at the real UI (lib/helpAsk)
 *   Send feedback…      the feedback box (lib/feedback.ts), unchanged
 *   Keyboard shortcuts  the shortcut sheet ("?" still opens it too)
 *   The welcome and how it works  Settings → General → Help: Show the
 *                       welcome again, the one-picture How MindFlock works
 *   What's new          this release's notes (components/whatsNew)
 *
 * No Docs row: the app links to no documentation site, and a made-up URL is
 * worse than none.
 *
 * An agent's drafted report (the MCP's `report_issue`) waiting for the person
 * to read is a calm accent mark on the button and a "1 draft" pill on Send
 * feedback… (useFeedbackDrafts) — the toast that offered it goes away, the
 * draft must not. A guest link has no feedback and no questions (the server
 * refuses a guest both): no rows, no read.
 *
 * A ui/Menu (SPEC §4.7): the one menu look, keys and type-ahead. It opens
 * UPWARD from the foot, right edges lined up, flipped and clamped inside the
 * window; its id is in the keymap's POPOVER_IDS
 * so a Delete or Ctrl+W pressed in it never reaches the session behind. */

import { useEffect, useState } from "react";
import { Icon, type IconName } from "../../icons";
import { btnClass } from "../ui/Button";
import { Tooltip } from "../ui/Tooltip";
import { Menu, useMenuTrigger, type MenuItem } from "../ui/Menu";
import { useUi } from "../../state/store";
import { useConfig } from "../../state/queries";
import { openFeedback, useFeedbackDrafts } from "../../lib/feedback";
import { openAskHelp } from "../../lib/helpAsk";
import { openWhatsNew } from "../whatsNew/WhatsNew";
import { openSettings } from "../../lib/openSettings";
import { revealInSettings } from "../palette/settingsSearch";
import { keymapVersion, subscribeKeymap } from "../../lib/keymap";
import { inShell } from "../../lib/shell";
import { usableShortcuts } from "../palette/ShortcutsSheet";
import { useDoctor } from "../../state/queries";
import { engineVersion } from "./engineVersion";

interface Row {
  key: string;
  label: string;
  icon: IconName;
  title: string;
  /** A shortcut or a pill, drawn at the row's right end. */
  aside?: { text: string; draft?: boolean; title?: string };
  run(): void;
}

/** A Help row as a ui/Menu row: a shortcut sits in the key column, a draft
 * count or the version in the detail. */
export function helpMenuItem(r: Row): MenuItem {
  const key = r.aside && !r.aside.draft && r.key === "shortcuts";
  return {
    id: r.key,
    label: r.label,
    icon: r.icon,
    shortcut: key ? r.aside!.text : undefined,
    detail: r.aside && !key ? r.aside.text : undefined,
    onSelect: r.run,
  };
}

/** `foot`: the sidebar foot's "? Help" (opens upward). `bar`: the upper
 * bar's ? between ⋯ and the gear (SPEC §5.1 row 8), an icon that opens
 * the same rows downward. */
export function HelpMenu({ variant = "foot" }: { variant?: "foot" | "bar" } = {}) {
  const guest = !!useConfig().data?.guest;
  const drafts = useFeedbackDrafts(!guest);
  const m = useMenuTrigger();
  const [, setKeysVer] = useState(keymapVersion());
  useEffect(() => subscribeKeymap(() => setKeysVer(keymapVersion())), []);
  const sheetKeys = usableShortcuts("sheet", !inShell());
  // The running release, at the What's new row's end (pass-2 m13: the top
  // bar's centre no longer carries it; the logo's tooltip does too).
  const version = engineVersion(useDoctor().data?.version);

  const draftLine =
    drafts === 1 ? "An agent drafted a report for you to read" : drafts + " reports drafted by an agent wait for you to read";
  const rows = ([
    !guest && {
      key: "ask",
      label: "Ask how something works…",
      icon: "help",
      title: "Ask a question about MindFlock: an answer from its docs, and where to find it",
      run: () => openAskHelp(),
    },
    !guest && {
      key: "feedback",
      label: "Send feedback…",
      icon: "send",
      title: drafts > 0 ? draftLine : "Tell us about a problem or an idea",
      aside: drafts > 0 ? { text: drafts === 1 ? "1 draft" : drafts + " drafts", draft: true, title: draftLine } : undefined,
      run: () => openFeedback(),
    },
    {
      key: "shortcuts",
      label: "Keyboard shortcuts",
      icon: "keyboard",
      title: "Every keyboard shortcut" + (sheetKeys.length ? " (" + sheetKeys.join(" / ") + ")" : ""),
      aside: sheetKeys.length ? { text: sheetKeys[0] } : undefined,
      run: () => useUi.getState().openDialogFor("shortcuts"),
    },
    {
      // The welcome and the one-picture "How MindFlock works" live in
      // Settings → General → Help; Help is where people look for them.
      key: "tours",
      label: "The welcome and how it works",
      icon: "play",
      title: "Show the welcome again, or see how MindFlock works in one picture",
      run: () => {
        openSettings("general");
        revealInSettings("#general-tours");
      },
    },
    {
      key: "whats-new",
      label: "What's new",
      icon: "update",
      title: version ? "MindFlock v" + version + " — this release's new features" : "This release's new features",
      aside: version ? { text: "v" + version, title: "The MindFlock version you are running" } : undefined,
      run: () => openWhatsNew(),
    },
  ] as (Row | false)[]).filter((r): r is Row => !!r);

  if (variant === "bar") {
    return (
      <>
        <Tooltip label="Help" kbd={usableShortcuts("help", !inShell())[0]}>
          <button
            {...m.triggerProps}
            id="tb-help-btn"
            type="button"
            className={btnClass("ghost", "sm") + " tb-icon"}
            aria-label={drafts > 0 ? "Help, " + draftLine.toLowerCase() : "Help"}
          >
            <Icon name="help" size={16} />
            {drafts > 0 && <span className="tb-dot" aria-hidden="true" />}
          </button>
        </Tooltip>
        {m.open && <Menu {...m.menuProps} id="help-menu" label="Help" side="bottom" align="end" entries={rows.map(helpMenuItem)} />}
      </>
    );
  }

  return (
    <>
      <button
        {...m.triggerProps}
        id="help-btn"
        type="button"
        className={"foot-link" + (drafts > 0 ? " has-draft" : "")}
        title={"Help — ask how something works, send feedback, keyboard shortcuts, what's new" + (drafts > 0 ? "\n" + draftLine : "")}
        aria-label={drafts > 0 ? "Help, " + draftLine.toLowerCase() : "Help"}
      >
        <span className="help-q" aria-hidden="true">
          ?
        </span>{" "}
        Help
        {drafts > 0 && <span className="help-draft-dot" aria-hidden="true" />}
      </button>
      {m.open && (
        <Menu
          {...m.menuProps}
          id="help-menu"
          label="Help"
          side="top"
          align="end"
          entries={rows.map(helpMenuItem)}
        />
      )}
    </>
  );
}
