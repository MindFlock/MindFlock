/** A test double for components/OverflowMenu: the real one is a ui/Menu,
 * which draws nothing until it is opened, so a server render of a Canvas
 * card shows only its ⋯ button. This one prints the trigger and the items it
 * is handed, in order, in the shape the old <details> menu had (with its own
 * class names) — what the Canvas tests read to check each ⋯'s words, order,
 * tooltips, ticks and danger:
 *
 *   <details class="ofm"><summary aria-label title>⋯</summary>
 *     <div class="ofm-list"><button type="button" class="ofm-item[ ofm-danger][ className]" title>…</button>…</div>
 *   </details>
 *
 *   vi.mock("../components/OverflowMenu", async (orig) => ({
 *     ...(await orig<typeof import("../components/OverflowMenu")>()),
 *     OverflowMenu: (await import("./overflowMenuStub")).OverflowMenuStub,
 *   })); */

import { createElement } from "react";
import { Icon } from "../icons";
import type { MenuItem } from "../components/OverflowMenu";

export function OverflowMenuStub({ label, items }: { label: string; items: MenuItem[] }) {
  if (!items.length) return null;
  return createElement(
    "details",
    { className: "ofm" },
    createElement("summary", { "aria-label": label, title: label }, createElement(Icon, { name: "more", size: 14 })),
    createElement(
      "div",
      { className: "ofm-list" },
      ...items.map((it) =>
        createElement(
          "button",
          {
            key: it.key,
            type: "button",
            className: "ofm-item" + (it.danger ? " ofm-danger" : "") + (it.className ? " " + it.className : ""),
            title: it.title,
            "aria-pressed": it.checked === undefined ? undefined : it.checked,
          },
          ...(it.checked ? [createElement(Icon, { key: "c", name: "check", size: 14 }), " ", it.label] : [it.label]),
        ),
      ),
    ),
  );
}
