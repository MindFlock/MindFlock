/** A status mark that is either a glyph of the icon set (a lib function's
 * `"check"`, `"st-failed"`) or a plain character ("…", "?", "!", "–"): the
 * name draws as `<Icon>`, the character as text. Lets pure lib code say which
 * mark a row wears without holding a Unicode symbol (SPEC §4.5). */
import { Icon, isIconName, type IconSize } from "../icons";

export function Mark({ mark, size = 12 }: { mark: string; size?: IconSize }) {
  return isIconName(mark) ? <Icon name={mark} size={size} /> : <>{mark}</>;
}
