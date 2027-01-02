/** `/` opened on a phone gives the desktop page, squeezed (the newcomer
 * walk, P2). The ruling: no forced redirect; on a narrow touch screen one
 * line at the top says where the phone page is, and a dismissal is
 * remembered on this device.
 *
 *   This is the desktop page. Open the phone page              ✕ */

import { useState } from "react";
import { isTouch } from "../../lib/touch";
import { useUi } from "../../state/store";
import { Button } from "../ui/Button";
import "./phonePageLine.css";

export const PHONE_LINE_KEY = "mf_phone_line_off";
export const PHONE_LINE_WORDS = "This is the desktop page.";
export const PHONE_LINE_LINK = "Open the phone page";

/** A narrow window on a touch screen, not dismissed before. */
export function showsPhoneLine(narrow: boolean, coarse: boolean, dismissed: boolean): boolean {
  return narrow && coarse && !dismissed;
}

function dismissedBefore(): boolean {
  try {
    return localStorage.getItem(PHONE_LINE_KEY) === "1";
  } catch {
    return false;
  }
}

export function PhonePageLine() {
  const narrow = useUi((s) => s.narrow);
  const [off, setOff] = useState(dismissedBefore);
  if (!showsPhoneLine(narrow, isTouch(), off)) return null;
  const dismiss = () => {
    try {
      localStorage.setItem(PHONE_LINE_KEY, "1");
    } catch {
      /* private mode: gone for this visit only */
    }
    setOff(true);
  };
  return (
    <div className="phone-page-line" role="note">
      <span>
        {PHONE_LINE_WORDS} <a href="/m">{PHONE_LINE_LINK}</a>
      </span>
      <Button variant="quiet" size="sm" icon="x" aria-label="Dismiss" onClick={dismiss} />
    </div>
  );
}
