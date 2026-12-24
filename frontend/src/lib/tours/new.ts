/** The New tour: the task, Start (a named project starts now; otherwise the
 * agent picks the folder and you review),
 * Set it up myself (pick it yourself), and what to do with the session
 * afterwards. Steps 1–3 point at the New dialog's own hooks (`new-task`,
 * `new-start`, `new-more`); step 4 at a session pane's Agent/Diff tabs and
 * its ⋯ menu (`pane-tabs`, `pane-menu`), and centres when no session is open
 * yet. Page 1 names no folder, so no step points at one. */
import type { TourDef } from ".";

export const NEW_TOUR: TourDef = {
  id: "new",
  title: "New",
  steps: [
    {
      target: '[data-tour="new-task"], #new-describe-text',
      title: "Say what to work on",
      body: "A session is one agent on its own branch — describe its task in plain words, and the agent starts on exactly this.",
    },
    {
      target: '[data-tour="new-start"], #new-describe-start, #new-create',
      title: "Start it",
      body: "Name a project and Start begins right away; otherwise your agent picks the folder and you check it before anything starts.",
    },
    {
      target: '[data-tour="new-more"], #new-describe-skip',
      title: "Or pick the folder yourself",
      body: "Set it up myself opens the full form, folder first, with your words as the task; each session still gets its own branch.",
    },
    {
      target: '[data-tour="pane-tabs"], [data-tour="pane-menu"]',
      title: "Then, in its pane",
      body: "Diff shows what changed; when the agent stops, More → Push or Open PR ships it; Close ends it (reopen it from Recently closed).",
    },
  ],
};
