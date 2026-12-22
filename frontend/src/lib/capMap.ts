/** A Map kept by session title (or a key built from one) that must not grow
 * for as long as the page is open: closed sessions leave their entry behind,
 * and a page left open for weeks sees hundreds of them.
 *
 * `setCapped` writes the entry as the newest and drops the oldest past `max`
 * (a Map iterates in insertion order, so re-setting a key renews it). What is
 * dropped is only a cache: the tab that wanted it fetches again. */
export function setCapped<K, V>(m: Map<K, V>, key: K, value: V, max: number): void {
  m.delete(key);
  m.set(key, value);
  while (m.size > max) m.delete(m.keys().next().value as K);
}
