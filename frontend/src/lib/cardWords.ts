/** The card word set as React state: a card re-words itself the moment the
 * set changes in Settings › General › Card buttons (lib/cardFace keeps the
 * choice, per browser). */

import { useSyncExternalStore } from "react";
import { cardWordSet, subscribeCardWords, type WordSet } from "./cardFace";

export function useCardWordSet(): WordSet {
  return useSyncExternalStore(subscribeCardWords, cardWordSet, () => "friendly" as WordSet);
}
