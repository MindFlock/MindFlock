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

/** Words that add nothing to what a line says. */
const LINE_FILLER = new Set("a an the to of in on at for and or with by from into please can could you we i my our your this that it is be some".split(" "));

/** A line's words that carry meaning, lightly stemmed ("to-dos" → "to",
 * "do"; "pages" → "page"). */
function meaningWords(text: string): string[] {
  return (String(text || "").toLowerCase().match(/[a-z0-9]+/g) || [])
    .filter((w) => !LINE_FILLER.has(w))
    .map((w) => (w.length > 3 && w.endsWith("s") && !w.endsWith("ss") ? w.slice(0, -1) : w));
}

/** Whether `line` only says what `name` says, in other words: every word
 * of it that carries meaning is in the name ("Make small web page" under
 * "make-small-web-page-keeps-to-do"). */
export function sameAsName(line: string, name: string): boolean {
  const words = meaningWords(line);
  if (!words.length || !name) return false;
  const inName = new Set(meaningWords(name));
  return words.every((w) => inName.has(w));
}

/** The row's second line under `name` (judge 6 newcomer 2): the task line,
 * unless it only says the name again in other words. Then the task as the
 * person wrote it, when it says more than the name; else nothing. */
export function taskLineUnder(inst: TaskSource, name: string): { text: string; title: string } {
  const line = taskLineOf(inst);
  if (!line.text || !sameAsName(line.text, name)) return line;
  const typed = firstLine(String(inst.task_headline_prompt || inst.last_prompt_full || inst.last_prompt || inst.task || "")).trim();
  if (typed && !sameAsName(typed, name)) return { text: typed, title: line.title };
  return { text: "", title: line.title };
}

/** The row's task line (the `.lineage.task-line` slot under the name; `wide`:
 * the row's own second line, under the chips too, `indent` px in). With
 * `name`, a line that only says the name again gives way (taskLineUnder). */
export function TaskLine({ inst, wide, indent, name }: { inst: TaskSource; wide?: boolean; indent?: number; name?: string }) {
  const { text, title } = name ? taskLineUnder(inst, name) : taskLineOf(inst);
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
