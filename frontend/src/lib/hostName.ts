/** "mac-mini.local" → "mac-mini": a Mac's own name for itself ends in its
 * network's ".local"; every place that names a computer says it without,
 * so one computer has one name on the screen. No imports: Home's pure
 * helpers (components/home/homeApi) use it too. */
export function shortHost(name: string): string {
  return name.replace(/\.local$/i, "");
}
