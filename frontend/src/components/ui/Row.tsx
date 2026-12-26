/** ui/Row — one setting (SPEC §4.7, §9.1 "Row grammar"): label · one line
 * of help · the control on the right · chips.
 *
 *   label    sentence case, at most 6 words
 *   help     one line, at most 80 characters: what it is, not how
 *   default  a number's default, written after the help: "· Default: 15"
 *   chips    scope or state words after the label ("This browser",
 *            "changed", "Beta") — strings become ui/Chip outlines
 *   children the control: a Switch, Segment, Field, Picker, Button…
 *
 * The control inside is named by the row: Switch, Segment, Field and
 * Picker read the row's label and help (`useRowLabels`) for their
 * aria-labelledby and aria-describedby when they are given no label of
 * their own, so a row never needs to repeat its words for a screen reader.
 *
 * Inside Settings, a row whose `id` (or `setting`) is a registry key also
 * gets the page's chips for it and a ⋯ with Copy key (RowExtrasContext,
 * settings/kit/ScopeChip), with nothing to do on the row's part.
 *
 * `id` makes the row a deep-link target: a link to `#<id>`, Settings
 * search and Changed from default land on it with `revealRow` (ui/Card),
 * which opens its card's More options fold, scrolls to it, tints it for 3 s
 * and focuses its control.
 *
 *   <Row id="sessions.idle" label="Sleep idle sessions" help="Frees memory after an hour" default="60 min">
 *     <Switch checked={on} onChange={setOn} />
 *   </Row> */

import { createContext, useContext, useId, type ReactNode } from "react";
import { Chip } from "./Chip";
import "./form.css";

export type RowLabels = { labelId: string; helpId?: string };

const RowContext = createContext<RowLabels | null>(null);

/** The label and help ids of the Row a control sits in, or null. */
export function useRowLabels(): RowLabels | null {
  return useContext(RowContext);
}

/** What a surrounding page adds to a row with a registry key: chips after
 * the row's own, and a ⋯ after its control. Null for a key it does not know.
 * `own` is the row's own chips. */
export type RowExtras = (key: string, own?: (string | ReactNode)[]) => { chips: string[]; menu?: ReactNode } | null;

/** Provided by Settings (settings/kit/ScopeChip `rowExtras`); absent
 * anywhere else, where a Row is exactly what it is given. */
export const RowExtrasContext = createContext<RowExtras | null>(null);

/** The help line with its default: "Frees memory · Default: 60 min". */
export function rowHelpText(help?: string, dflt?: string | number): string {
  const d = dflt === undefined || dflt === "" ? "" : "Default: " + dflt;
  return [help, d].filter(Boolean).join(" · ");
}

export type RowProps = {
  label: ReactNode;
  help?: string;
  /** The default value, shown after the help as "Default: N". */
  default?: string | number;
  /** Chips after the label: strings are drawn as outline chips. */
  chips?: (string | ReactNode)[];
  /** The deep-link target id (`#<id>`). */
  id?: string;
  /** The registry id (`group.field`) of a row whose `id` is a screen's own:
   * search and Changed from default land on it by this (ui/Card revealRow). */
  setting?: string;
  children?: ReactNode;
  className?: string;
};

export function Row({ label, help, default: dflt, chips, id, setting, children, className }: RowProps) {
  const auto = useId();
  const labelId = auto + "-label";
  const helpText = rowHelpText(help, dflt);
  const helpId = helpText ? auto + "-help" : undefined;
  const extrasFor = useContext(RowExtrasContext);
  const extras = extrasFor ? extrasFor(setting || id || "", chips) : null;
  const allChips = extras?.chips.length ? [...(chips || []), ...extras.chips] : chips;
  const ctl = children !== undefined && children !== null;
  return (
    <div id={id} className={"ui-row" + (className ? " " + className : "")} data-ui-row="" data-setting={setting && setting !== id ? setting : undefined}>
      <div className="ui-row-text">
        <div className="ui-row-head">
          <span id={labelId} className="ui-row-label">
            {label}
          </span>
          {allChips?.length
            ? allChips.map((c, i) =>
                typeof c === "string" ? (
                  <Chip key={i} outline>
                    {c}
                  </Chip>
                ) : (
                  <span key={i} className="ui-chips">
                    {c}
                  </span>
                ),
              )
            : null}
        </div>
        {helpText ? (
          <p id={helpId} className="ui-row-help" title={helpText}>
            {helpText}
          </p>
        ) : null}
      </div>
      {ctl || extras?.menu ? (
        <div className="ui-row-ctl">
          {ctl ? <RowContext.Provider value={{ labelId, helpId }}>{children}</RowContext.Provider> : null}
          {extras?.menu}
        </div>
      ) : null}
    </div>
  );
}

/** The aria naming a control takes: its own label when it has one, else
 * its Row's label and help. */
export function controlNaming(own: { label?: string; labelledBy?: string; describedBy?: string }, row: RowLabels | null) {
  const labelledBy = own.labelledBy ?? (own.label ? undefined : row?.labelId);
  return {
    "aria-label": own.label,
    "aria-labelledby": labelledBy,
    "aria-describedby": own.describedBy ?? row?.helpId,
  };
}
