/** The icon-only rule (SPEC §4.5): every button or link whose only content is
 * an icon has an `aria-label` (or `aria-labelledby`) and a tooltip (`title`,
 * or `data-tip` for a drawn tooltip).
 *
 * `findUnlabelledIconOnly(html)` reads server-rendered markup
 * (react-dom/server) and returns the opening tag of each icon-only button or
 * link that breaks the rule; a test of any screen can assert it is empty. */

const CONTROL = /<(button|a)\b([^>]*)>([\s\S]*?)<\/\1>/g;

function hasAttr(attrs: string, name: string): boolean {
  const m = new RegExp("\\s" + name + '="([^"]*)"').exec(attrs);
  return !!m && m[1].trim() !== "";
}

function isIconOnly(inner: string): boolean {
  if (!/<svg\b[^>]*class="[^"]*\bmf-icon\b/.test(inner)) return false;
  const text = inner
    .replace(/<svg\b[\s\S]*?<\/svg>/g, "")
    .replace(/<[^>]+>/g, "")
    .replace(/&nbsp;|&#160;/g, "")
    .trim();
  return text === "";
}

export function findUnlabelledIconOnly(html: string): string[] {
  const bad: string[] = [];
  for (const m of html.matchAll(CONTROL)) {
    const [, tag, attrs, inner] = m;
    if (!isIconOnly(inner)) continue;
    const named =
      hasAttr(attrs, "aria-label") ||
      hasAttr(attrs, "aria-labelledby") ||
      // An icon given its own label names the control for a screen reader.
      /<svg\b[^>]*\baria-label="[^"]+"/.test(inner);
    const tip = hasAttr(attrs, "title") || hasAttr(attrs, "data-tip");
    if (!named || !tip) bad.push("<" + tag + attrs + ">");
  }
  return bad;
}
