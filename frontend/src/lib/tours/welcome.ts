/** "Show me around (1 min)", the only tour (SPEC §10.1, the landing row):
 * three coach marks after the first session starts — About this page (what
 * every page has, at the top right, at the end of the row with Needs you), Needs you (where the
 * agent tells you it wants you) and + New (the next session). Esc ends it.
 *
 * About this page's hook is `data-tour="about-this-page"`; until the button
 * carries it (or while the bar has folded it away) the first step centres
 * its card and still reads right. */
import type { TourDef } from ".";

export const WELCOME_TOUR: TourDef = {
  id: "welcome",
  title: "Welcome",
  steps: [
    {
      target: '[data-tour="about-this-page"]',
      title: "About this page",
      body: "Every page has About this page at the top right. Click it to read what the page is for; it never opens by itself.",
    },
    {
      target: '[data-tour="needs-you"], #todo-btn',
      title: "Needs you",
      body: "When an agent wants you (a question, a check, a stop) it lands here, so keep working until the count says otherwise.",
    },
    {
      target: '[data-tour="new"], #new-btn',
      title: "+ New",
      body: "Start the next session here: each agent works on its own branch, so several can run at once.",
    },
  ],
};
