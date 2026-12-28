/** The card for a start the server refused: `errorPop`, plus "Copy command"
 * when the refusal names the `mindflock …` command that allows it (someone
 * else's pull request: backend/web/core/pr_allow.py). */

import { copyText } from "./clipboard";
import { errorPop } from "./errorPop";
import { toast } from "./toast";

/** The command a refusal names (`run \`mindflock allow-pr o/r#7\``), "" when it
 * names none. */
export function commandIn(detail: string): string {
  return /`(mindflock [^`\n]+)`/.exec(detail)?.[1] || "";
}

export function refusalPop(title: string, detail: string): void {
  const cmd = commandIn(detail);
  if (!cmd) {
    errorPop(title, detail);
    return;
  }
  errorPop(title, detail, [
    {
      label: "Copy command",
      primary: true,
      title: cmd,
      run: () =>
        void copyText(cmd).then((ok) =>
          toast(ok ? "Copied. Run it in a terminal, then start this again" : "Couldn't copy: " + cmd)
        ),
    },
  ]);
}
