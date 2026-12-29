/** The answer block on a tile tab that does not show the agent's terminal
 * (Shell, Diff, Queue, Map…): the full block at the top, so a prompt is
 * answered there too (w138). On the Agent tab the terminal shows the prompt
 * itself and the tile's decision line (PaneDecision → the compact card) is
 * the block's slim line; this draws nothing there.
 *
 * Mounted by the tile (components/grid/Pane.tsx), one line:
 *   {tab !== "agent" && <TileAnswer title={title} />}
 *
 * It reads the server's card for the session from the one list (no fetch of
 * its own) and draws its `answer`. */

import { useMemo } from "react";
import { useServerCards } from "../../lib/outwardKeys";
import { normAnswer } from "../../lib/answerBlock";
import { AnswerBlock } from "./AnswerBlock";

export function TileAnswer({ title }: { title: string }) {
  const cards = useServerCards();
  const model = useMemo(() => {
    const c = (cards || []).find((x) => x.session?.title === title && x.answer);
    return normAnswer(c?.answer);
  }, [cards, title]);
  // An unread prompt: the Agent tab's terminal is where it is answered.
  if (!model || model.shape === "unread") return null;
  return (
    <div className="tile-answer">
      <AnswerBlock title={title} model={model} active={false} />
    </div>
  );
}
