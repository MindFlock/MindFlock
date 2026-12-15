import type { Instance } from "../../api/types";
import { firstLine } from "../../lib/format";

type TaskSource = Partial<
  Pick<
    Instance,
    | "purpose"
    | "purpose_source"
    | "task_headline"
    | "task_headline_prompt"
    | "last_prompt"
    | "last_prompt_full"
    | "task"
  >
>;

/** The tooltip's first line on a summary a model wrote. */
export const MODEL_PURPOSE_NOTE = "Summary written by a model from your prompts";

/** What a rail row says the session is for, and what its hover shows.
 *
 * The session's `purpose` first — one plain sentence about what it is for,
 * either a summary a model wrote from your prompts (`purpose_source`
 * "model") or your own prompt (`"prompt"`). Without one (an older server, or
 * none yet): the server's task headline — the newest MEANINGFUL prompt as a
 * short verb phrase ("Fix pin bar below terminal"; backend/task_headline.py),
 * which a "continue" or "yes" does not replace — then the newest prompt's
 * first line, then the create task's.
 *
 * The tooltip says where the words came from: on a model's summary, that it
 * is one, then the prompt it summed up; on a prompt, the prompt itself as
 * typed (`task_headline_prompt` for a headline — the prompt it was read
 * from — so a later "continue" never becomes the hover of a real task).
 * "" for no task. */
export function taskLineOf(inst: TaskSource): { text: string; title: string } {
  const prompt = String(
    inst.task_headline_prompt || inst.last_prompt_full || inst.last_prompt || inst.task || "",
  ).trim();
  const purpose = String(inst.purpose || "").trim();
  if (purpose) {
    const text = firstLine(purpose).trim();
    if (inst.purpose_source === "model")
      return { text, title: MODEL_PURPOSE_NOTE + (prompt ? "\n\n" + prompt : "") };
    return { text, title: purpose };
  }
  const text = String(inst.task_headline || inst.last_prompt || firstLine(inst.task) || "").trim();
  return { text, title: prompt || text };
}

/** The row's task line (the `.lineage.task-line` slot under the name; `wide`:
 * the row's own second line, under the chips too, `indent` px in). */
export function TaskLine({ inst, wide, indent }: { inst: TaskSource; wide?: boolean; indent?: number }) {
  const { text, title } = taskLineOf(inst);
  if (!text) return null;
  return (
    <span
      className={"lineage task-line" + (wide ? " wide" : "")}
      title={title}
      style={wide && indent ? { marginLeft: "var(--name-x, " + indent + "px)" } : undefined}
    >
      {text}
    </span>
  );
}
