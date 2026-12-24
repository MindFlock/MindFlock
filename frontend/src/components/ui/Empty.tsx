/** ui/Empty — what a place says when it has nothing in it (SPEC §4.7):
 * an icon at 24, or the flock at 48 · a title at 15 · one line · one
 * button. The flock is for the empty states of your own work (no sessions
 * yet, nothing needs you); an icon for the rest (no results, no routes).
 *
 *   <Empty flock title="Nothing needs you" line="When an agent asks, it shows up here." />
 *   <Empty icon="search" title="No settings match “zzz”" line="Try fewer letters."
 *          action={{ label: "Clear the search", onClick: clear }} /> */

import type { ReactNode } from "react";
import { Icon, type IconName } from "../../icons";
import { Button, type ButtonVariant } from "./Button";
import "./form.css";

export type EmptyAction = { label: string; onClick(): void; icon?: IconName; variant?: ButtonVariant };

export type EmptyProps = {
  title: string;
  line?: ReactNode;
  /** A glyph at 24 px. */
  icon?: IconName;
  /** The flock at 48 px, instead of an icon. */
  flock?: boolean;
  /** The one button: an action, or your own node. */
  action?: EmptyAction | ReactNode;
  className?: string;
};

function isAction(a: unknown): a is EmptyAction {
  return !!a && typeof a === "object" && "label" in a && "onClick" in a;
}

export function Empty({ title, line, icon, flock, action, className }: EmptyProps) {
  return (
    <div className={"ui-empty" + (className ? " " + className : "")}>
      {flock ? (
        <span className="ui-empty-icon ui-empty-flock">
          <Icon name="flock" size={24} />
        </span>
      ) : icon ? (
        <span className="ui-empty-icon">
          <Icon name={icon} size={24} />
        </span>
      ) : null}
      <h3 className="ui-empty-title">{title}</h3>
      {line ? <p className="ui-empty-line">{line}</p> : null}
      {action ? (
        <div className="ui-empty-act">
          {isAction(action) ? (
            <Button variant={action.variant ?? "secondary"} icon={action.icon} onClick={action.onClick}>
              {action.label}
            </Button>
          ) : (
            action
          )}
        </div>
      ) : null}
    </div>
  );
}
