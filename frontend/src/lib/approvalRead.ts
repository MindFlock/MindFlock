/** A card about code MindFlock held back (backend core/setup_trust; the
 * served card's `trust`) takes no key until the person has read it.
 *
 * Its Yes never has a key (the server marks it `careful`). Its No, and every
 * other key, waits until the person opened its "What would run" fold or put
 * the card in front of them on purpose (a click on it, Alt+A on the corner
 * card): a key typed for something else never answers it. Remembered per
 * card for as long as the page is open; a changed text is a new card, so it
 * must be read again. */

const read = new Set<string>();

/** The person opened `key`'s text, or went to the card on purpose. */
export function markRead(key: string): void {
  if (key) read.add(key);
}

/** Has the person read card `key` (see the header)? */
export function wasRead(key: string): boolean {
  return read.has(key);
}

/** What a key on such a card says before it was read. */
export const READ_FIRST_LINE = "No key answers this card until you open “What would run” or click the card. Read it first, or click a button.";

/** For tests: forget every card read. */
export function forgetRead(): void {
  read.clear();
}
