/** What's new — one entry per release, NEWEST FIRST (docs/vision/whats-new.md).
 *
 * Cutting a release (docs/development.md "Cutting a release"): add an entry for
 * the tag. `big: true` pops the What's new window once for everyone who updates
 * to it (lib/whatsNew.ts decides); a `big: false` entry only shows under "Also in
 * this release" beside a big one, or when someone reopens What's new.
 * tests/unit/test_whats_new.py fails a minor/major release with no entry.
 *
 * Words: docs/vocabulary.md (route, stop, saved route, behaviors, Verify, Halt,
 * Needs you, Sky, Grid). Each body is one or two plain sentences: what it is and
 * why you'd care. An `action.run` is an id from WHATS_NEW_ACTIONS
 * (components/whatsNew/actions.ts); an unknown id draws no button. */

export interface WhatsNewAction {
  /** The button's words ("Show me"). */
  label: string;
  /** An id from components/whatsNew/actions.ts. */
  run: string;
}

export interface WhatsNewFeature {
  title: string;
  body: string;
  action?: WhatsNewAction;
}

export interface WhatsNewRelease {
  /** "major.minor.patch", as in pyproject.toml. */
  version: string;
  /** "YYYY-MM-DD". */
  date: string;
  /** True pops the window once after an update to this release. */
  big: boolean;
  headline: string;
  features: WhatsNewFeature[];
}

export const RELEASES: WhatsNewRelease[] = [
  {
    version: "0.24.0",
    date: "2026-12-21",
    big: true,
    headline: "Ideas, the Router, and what a schedule costs",
    features: [
      {
        title: "Drop ideas in, MindFlock starts them later",
        body:
          "Ideas in the top bar is a backlog: type an idea and press Enter, or paste a list. When there is room, it starts the next one as a session of its own.",
        action: { label: "Show me", run: "ideas" },
      },
      {
        title: "Only when there are free cycles",
        body:
          "An idea starts only while the 5-hour window is under 60% used, the week under 80%, and the machine has memory to spare, one at a time. The window says why it is waiting, and you can change the limits.",
      },
      {
        title: "One box for every session",
        body:
          "The Router (Alt+P) takes a prompt and sends it to the session it belongs to. Name one (\"@login-fix run the tests\") or just say what you want; when it isn't sure, it asks which one, and \"Wrong one?\" sends it elsewhere.",
        action: { label: "Show me", run: "router" },
      },
      {
        title: "What a scheduled job costs",
        body:
          "Every scheduled run is measured: how long it took and how much of the 5-hour window and the week it used. Schedule shows the average on each card, and the usage gauge lists what each job eats in a week.",
        action: { label: "Show me", run: "schedule" },
      },
    ],
  },
  {
    version: "0.23.0",
    date: "2026-12-17",
    big: false,
    headline: "Share a saved route",
    features: [
      {
        title: "Hand a route to someone else",
        body:
          "A saved route can be exported to a file and imported on another machine, from the stops catalog: Export to a file on a route's menu, Import beside Saved routes. Import also takes a link, so a team can keep its routes in a repository.",
      },
      {
        title: "An import starts nothing",
        body:
          "An imported route is added beside your own and never replaces one. A schedule arrives paused, and the file leaves out what belongs to one machine, like a webhook's secret address and local folders.",
      },
    ],
  },
  {
    version: "0.22.0",
    date: "2026-12-16",
    big: true,
    headline: "To-dos that check themselves",
    features: [
      {
        title: "An agent checks it at the right time",
        body:
          "A to-do like \"after it merges, confirm the nightly job still runs\" no longer sits on you. It waits for the pull request to merge, for the change to be live, or for a time; then an agent checks it and closes it with what it found.",
      },
      {
        title: "Asked once, for what changes something real",
        body:
          "A step that reaches outside the code, like a deploy or a publish, waits for you. The card says what happened and quotes the one action; Approve has an agent do exactly that, and nothing else.",
      },
      {
        title: "For you, and Handled for you",
        body:
          "Your list keeps what only you can do under For you. Below it, Handled for you shows what is waiting, what is being checked now and what was checked, with See what it found.",
      },
      {
        title: "Hand over what is already there",
        body:
          "A to-do that reads like something to check after a merge gets an offer to let an agent check it then. Any to-do's menu has Have an agent check this later.",
      },
      {
        title: "Your Mac's memory and CPU",
        body:
          "A Mac now measures its memory and CPU use, so its gauges show real numbers. The Mem popover and Settings, Your computers list your other computers with cores, CPU and free memory, without opening one of their sessions.",
      },
    ],
  },
  {
    version: "0.21.0",
    date: "2026-12-15",
    big: true,
    headline: "You're told when a run nobody was watching fails",
    features: [
      {
        title: "Runs that fail while you're away",
        body:
          "A scheduled or automatic run that doesn't succeed, or an agent that turns out to be signed out, now tells you: in the bell, in Needs you and on your phone. An agent that can't start for a reason outside its task tries again by itself, and its row has a Try again button.",
      },
      {
        title: "Routes on your other computers",
        body:
          "A route waiting on another of your computers can be moved on from this one: Retry, Skip and the other answers on its card work from here.",
      },
      {
        title: "MindFlock watches its own memory",
        body:
          "A shared server that grows past its allowance is restarted when nothing is using it, and you are asked the first time. The Mem popover has a MindFlock itself section, and the switch is in Settings, General.",
      },
      {
        title: "Decisions and the rail",
        body:
          "A click on a session in Decisions always does something. A rail row keeps its marks and its close button inside the row at any width and says its state once. Every button in the app now follows one design.",
      },
    ],
  },
  {
    version: "0.20.0",
    date: "2026-12-15",
    big: true,
    headline: "Sessions on your other computers, and a calmer window",
    features: [
      {
        title: "Your other computers",
        body:
          "With more than one computer linked, New has a Runs on choice, and a session can move to another computer with its branch and its task. A move that is under way says so on the row and can be cancelled until the copy there has started.",
      },
      {
        title: "One door for what needs you",
        body:
          "Needs you is the only button on the top bar for it; Your list is a tab inside. Decisions opens one card at a time again, with a List switch beside it, and its buttons and head are tidied.",
      },
      {
        title: "Tabs that come when they matter",
        body:
          "Map is no longer in every header. It arrives by itself when a merge is in trouble, a rule is hit or a plan waits for you. Thread is gone; the lead of a team run gets a Team run tab.",
      },
      {
        title: "Quieter and easier to read",
        body:
          "On a rail row the menu and close buttons sit at the top right, on the name's line. Manual order stays as you set it. The long-command card shows only for a command that is using a whole core, and strained gauges read on a bar of any colour.",
      },
    ],
  },
  {
    version: "0.19.0",
    date: "2026-12-15",
    big: true,
    headline: "One place for what needs you, and every page gone over to be easier to follow",
    features: [
      {
        title: "Needs you",
        body:
          "To-do and Decisions are one place now. Needs you on the top bar opens Decisions at the session you are on, as a list or one card at a time, with Your list, Couldn't do, Left over and History as tabs. The order is the same in the list, the cards, the bell and on the phone.",
      },
      {
        title: "Settings that hide nothing",
        body:
          "The short Settings list is ten screens under plain headings, and Show all settings names what is behind it. Accounts and Disk cleanup are in the short list, advanced rows are a fold you can open, and search finds everyday words such as awake or second login.",
      },
      {
        title: "A clearer workspace",
        body:
          "Session names on the rail are no longer cut short, and a busy session folds its extra marks into +N. Tiles name their tabs when there is room, and New, Set it up myself asks for the task first.",
      },
      {
        title: "Schedule and the phone",
        body:
          "Choosing what starts a route is a short form with your installed agents first. On the phone, Stop is on the Chat screen, a tapped session keeps its sheet open, and buttons are large enough to tap.",
      },
    ],
  },
  {
    version: "0.18.0",
    date: "2026-12-14",
    big: true,
    headline: "Decide one card at a time, and a machine that stays responsive under load",
    features: [
      {
        title: "Decisions",
        body:
          "A new view (Alt+J) shows everything waiting on you as one card at a time: approve, reject, steer or leave for later. Steer still works when the session is offline, closed or deleted: it brings the session back, or starts a new one with the same context.",
      },
      {
        title: "Fair share",
        body:
          "When the CPU is busy, sessions that have been heavy for a while take a smaller share and new work gets room. Nothing is stopped or capped, and a slowed row says so with a way to give it full speed. On Linux and WSL; switch it off in Settings, General.",
      },
      {
        title: "A calmer To-do",
        body:
          "One list, most urgent first, with one button per row and the rest behind a menu. The item you pick opens in full beside it, and + Add goes straight to your own list.",
      },
      {
        title: "Plainer names, gauges in the top bar",
        body:
          "Intake is now Incoming work, Sky is Overview and Grid is Terminals; the old names still find them in search and voice. Agent usage, CPU and memory moved to the top bar, so the rail has more room for sessions.",
      },
    ],
  },
  {
    version: "0.17.0",
    date: "2026-12-11",
    big: true,
    headline: "See how much agent work you send back, and retry what agents couldn't do",
    features: [
      {
        title: "Sent back, in the Workflow report",
        body:
          "Workflow now shows how often you send an agent's finished work back against how often you take it, week by week, with the repos sent back most and the notes you wrote. When the share climbs, tighten your checks before handing agents bigger jobs.",
      },
      {
        title: "A Couldn't do list",
        body:
          "Put a session on it from its menu with the reason it failed, or let a worker that reports failure land there by itself. It lives in the To-do window, and Try again starts the task over on a newer model when one is offered.",
      },
      {
        title: "Four saved prompts for asking for more",
        body:
          "New's saved prompts gain four: divide the estimate by 30 and sort what would stop it, what a new team would build, say what done means first, and what the agent is missing to check its own work.",
      },
    ],
  },
  {
    version: "0.16.0",
    date: "2026-12-10",
    big: true,
    headline: "More agents, an honest status, and a pull-request loop you can see.",
    features: [
      {
        title: "45 agent CLIs",
        body:
          "Gemini, Cursor, Hermes, Amp, Crush and the rest are in the agent picker when you start a session. The newest ones were set up from their own docs and have not all been run yet.",
      },
      {
        title: "Checks on a pull request",
        body:
          "A session with a pull request shows each check as a row with the end of its log. Fix checks and Resolve comments hand the failures to the agent, and you can leave notes on lines in the Diff tab.",
      },
      {
        title: "Status that says what happened",
        body:
          "A send now reads sent, queued or unconfirmed. A session says Stopped by you, or that it can't confirm it finished, instead of guessing.",
      },
      {
        title: "Setup commands wait for your OK",
        body:
          "A repository's own setup commands run only after you approve them, the first time and when they change. Text from tickets and pull requests reaches the agent as quoted data.",
      },
      {
        title: "Quieter phone, better keys",
        body:
          "The phone stays quiet while you are at the desktop. Its key bar has Stop, Yes, Always and No for each agent, and you can rearrange it.",
      },
      {
        title: "To-do: quiet checks and steps you tick off",
        body:
          "Have an agent check a to-do without opening a pane; its work shows in the To-do window. Your own steps each get a box to tick.",
      },
    ],
  },
  {
    version: "0.15.6",
    date: "2026-12-09",
    big: false,
    headline: "To-do details read like a page.",
    features: [
      {
        title: "Markdown in to-dos",
        body:
          "A to-do's details and the agent's answers now show headings, lists, task boxes, quotes, bold, inline code and clickable links. In the To-do dialog's right pane they read at a larger size in a framed area.",
      },
    ],
  },
  {
    version: "0.15.5",
    date: "2026-12-09",
    big: false,
    headline: "A to-do opens on the right.",
    features: [
      {
        title: "To-do detail pane",
        body:
          "In the To-do dialog, click one of your to-dos and it opens in the right-hand pane: details, Have an agent check, the chat, priority, due date and link. With nothing blocked and nothing to check, your first to-do opens there.",
      },
    ],
  },
  {
    version: "0.15.4",
    date: "2026-12-08",
    big: true,
    headline: "To-do moves to the top bar, and agent work comes back to you to check.",
    features: [
      {
        title: "To-do in the top bar",
        body:
          "To-do sits next to Intake (Alt+T). Its red count is agents blocked on you, answered right in the dialog; its purple count is work ready to check plus to-dos that need you. Pin as pane keeps the old grid pane.",
      },
      {
        title: "Ready to check",
        body:
          "Finished agent work gets a check card: what the agent says it did, the proof behind each claim (or \"claim only\"), steps to check it yourself, and Looks good, Send back or Have an agent check all.",
      },
      {
        title: "The bell is a feed",
        body:
          "What waits on you lives in To-do now; the bell keeps the history of what happened. Verify steps and Wait for me stops are no longer copied into your list.",
      },
    ],
  },
  {
    version: "0.15.3",
    date: "2026-12-08",
    big: false,
    headline: "Hand a to-do to an agent.",
    features: [
      {
        title: "Have an agent check",
        body:
          "Many to-dos are things an agent can do itself. Click the sparkle on a to-do and the session that added it (or a new one) checks it and reports back under the to-do, ticking it off only when it verified it.",
      },
    ],
  },
  {
    version: "0.15.2",
    date: "2026-12-08",
    big: false,
    headline: "Delete a scheduled saved route from Schedule.",
    features: [
      {
        title: "Delete from Schedule",
        body:
          "A saved route that starts on a timer now has Delete on its Schedule card, so you can remove it without leaving the dialog. Built-in routes can still be paused or have their schedule stopped.",
      },
    ],
  },
  {
    version: "0.15.1",
    date: "2026-12-07",
    big: false,
    headline: "Ask the agent what a to-do means.",
    features: [
      {
        title: "Chat with a to-do",
        body:
          "Click the speech bubble on a to-do an agent added and ask what exactly it needs. The session that wrote it answers under the to-do, and can rewrite it if the answer changes what you have to do.",
      },
    ],
  },
  {
    version: "0.15.0",
    date: "2026-12-07",
    big: true,
    headline: "Follow-ups, one To-do window, and a phone page built around your whole flock.",
    features: [
      {
        title: "Follow-ups: find out later whether it worked",
        body:
          "Say what you changed, what you want to find out and when. At that time an agent checks, a command runs or you get a reminder, and the answer lands in Needs you. Agents can add one themselves when they start something whose result only shows later.",
      },
      {
        title: "To-dos and follow-ups in one window",
        body:
          "Open the To-do window: follow-ups that need you lead Needs you, the ones being watched sit under your to-dos, and Follow up… adds one.",
      },
      {
        title: "Select several, delete them at once",
        body:
          "In the To-do window, Shift+click selects a range and Ctrl+click one more row. Delete them (or mark them done) from the bar at the bottom, with Undo for a few seconds.",
      },
      {
        title: "The phone opens on your whole flock",
        body:
          "Your phone page now starts on every session, grouped by what needs you, with the answer one tap away. Tap a session for its chat, live screen, shell and diff. ?layout=classic brings back the old page.",
      },
    ],
  },
  {
    version: "0.14.39",
    date: "2026-12-01",
    big: false,
    headline: "Start a session from one sentence.",
    features: [
      {
        title: "Name the project and it starts",
        body:
          "New session's first page is just your sentence and Start. Name a project you've worked in and it starts right away on a new branch; otherwise your agent picks the folder and you check it first. To pick the folder yourself, use Set it up myself.",
      },
    ],
  },
  {
    version: "0.14.38",
    date: "2026-11-30",
    big: false,
    headline: "Pick the model, make a folder from your phone, and reach your other computers.",
    features: [
      {
        title: "Choose a model when you start a session",
        body:
          "New session has a Model choice (Fable, Opus, Sonnet or Haiku for Claude), on the desktop and on your phone. Leave it on Default and the agent uses whatever it normally does.",
      },
      {
        title: "New folder on your phone",
        body:
          "Starting a session on your phone, the folder list now has New folder…: type a name, pick where it goes, and the session starts in it with a fresh git repo.",
      },
      {
        title: "Workers on every prompt, on any of your computers",
        body:
          "Turn Workers on every prompt on or off for a session running on another of your computers, from the same picker, menu and Alt+Shift+G as your own.",
      },
      {
        title: "That computer's memory and usage",
        body:
          "Click a session on another of your computers and the sidebar's Memory and Usage rows show that computer's numbers, named for it. Click one of yours to get this machine's back.",
      },
    ],
  },
  {
    version: "0.14.37",
    date: "2026-11-27",
    big: true,
    headline: "Put any session on its own screen.",
    features: [
      {
        title: "Pop-out windows",
        body:
          "Drag a session's pane header out of the window, like a browser tab, and it opens in a window of its own that you can put on another screen. Drag it back onto the grid, or press Back to main window, and it returns to the spot it left.",
      },
      {
        title: "Out of one model, on to the next",
        body:
          "When a session runs out of Fable, every new session and restart on that account now starts on Opus until Fable is back, instead of hitting the limit first.",
      },
    ],
  },
  {
    version: "0.14.8",
    date: "2026-11-11",
    big: false,
    headline: "Your team's PR rules as a route.",
    features: [
      {
        title: "Review against your rules",
        body:
          "A route's Review stop can now run a security review, or a standards review that follows your team's own rules, and every finding must be fixed or answered in writing.",
      },
      {
        title: "Wait for the bot reviewer",
        body:
          "Reviews settle can require a reviewer such as CodeRabbit: it waits for its review, and says the PR needs a human when it never comes or comments stay open after five rounds.",
      },
      {
        title: "A round of fixes from a code review",
        body:
          "Verify, held workers, the memory gauge, terminals and diff counts each got fixes for edge cases a review turned up.",
      },
    ],
  },
  {
    version: "0.14.7",
    date: "2026-11-10",
    big: false,
    headline: "MindFlock leaves your git staging alone.",
    features: [
      {
        title: "Your staged files stay yours",
        body:
          "Showing a session's changes no longer marks new files as added or stages deletions in your repo. What you stage is only what you staged.",
      },
      {
        title: "Verify, said plainly",
        body:
          "Voice now says \"needs you to confirm it's verified\" and \"failed its verify\", and the desktop's \"what needs me\" includes sessions waiting on your confirm.",
      },
    ],
  },
  {
    version: "0.14.6",
    date: "2026-11-10",
    big: false,
    headline: "Terminals work on every Linux install.",
    features: [
      {
        title: "Terminals on fresh Linux installs",
        body:
          "On a Linux machine whose Python was set up by the installer, session terminals and sign-in terminals failed to open since 0.14.4. They open again, and starting a session never copies the whole server anymore.",
      },
    ],
  },
  {
    version: "0.14.5",
    date: "2026-11-10",
    big: false,
    headline: "Verify on your phone, and a steadier server.",
    features: [
      {
        title: "Confirm verified from the phone",
        body:
          "The phone shows Verifying and Verified like the desktop, lists the steps that need you, and has Confirm verified and Not verified buttons, plus a Verify action in a session's menu.",
      },
      {
        title: "Login terminals can't freeze the server",
        body:
          "Sign-in terminals and the ticket log no longer copy the whole server to start, and terminal typing and closing happen off its main thread.",
      },
    ],
  },
  {
    version: "0.14.4",
    date: "2026-11-10",
    big: false,
    headline: "Verify is the session's own agent checking its work.",
    features: [
      {
        title: "Verifying, in the session",
        body:
          "Verify asks the session's own agent to write real test steps for what it built and work through them while you watch. A Verifying pill shows it is at work, and anything only you can do, it tells you.",
      },
      {
        title: "You confirm when a step is yours",
        body:
          "If any step needs a person, Verify waits for you: Confirm verified or Not verified, right on the pane, the bell or the route's stop.",
      },
      {
        title: "No more white panes",
        body:
          "Terminals repaint when the window comes back, so a pane no longer stays blank until you scroll. New agents also stop waiting on a memory reading that was never short.",
      },
    ],
  },
  {
    version: "0.14.3",
    date: "2026-11-10",
    big: false,
    headline: "Memory warnings you can trust, and voice that sends.",
    features: [
      {
        title: "Memory reads real trouble",
        body:
          "Low and critical now mean processes are stalling on memory, swap is being read back, or Windows is near its commit limit, held for 30 seconds, and each warning names the signal. Starts no longer wait while WSL has gigabytes it can reuse.",
      },
      {
        title: "Over sends again",
        body:
          "Saying \"over\" presses Enter again, and \"over and out\" sends what is already in the box. Voice also stays on when memory gets low.",
      },
      {
        title: "Verify talks to you in the session",
        body:
          "Check now hands the behaviors to the session that wrote the work: they show up on its todo list, and you can talk to it while it walks them.",
      },
    ],
  },
  {
    version: "0.14.2",
    date: "2026-11-09",
    big: false,
    headline: "Verify you can hand to an agent, start to finish.",
    features: [
      {
        title: "Checks an agent can walk",
        body:
          "Each behavior now says what to do and what to expect, in order, so the checker triggers things itself instead of waiting for someone to have used the feature.",
      },
      {
        title: "Agent only means the agent does it all",
        body:
          "Choose Agent only on a Verify stop, or \"Let the agent walk every behavior\" on a Behaviors card, and the agent tries your steps too. It needs evidence to pass one, and it still asks you for what it can't do.",
      },
      {
        title: "Checks start on the right commit",
        body:
          "MindFlock now checks out the code under test before the checker starts, so a check no longer fails on its first step.",
      },
    ],
  },
  {
    version: "0.14.1",
    date: "2026-11-09",
    big: false,
    headline: "Your assigned epics, in their own tab.",
    features: [
      {
        title: "Intake → Epics",
        body:
          "Every Shortcut epic you own is listed in its own Intake tab, grouped by state, with how many of your stories are left. Start any of them; the ones in your auto-start states still start by themselves.",
      },
    ],
  },
  {
    version: "0.14.0",
    date: "2026-11-09",
    big: true,
    headline: "Talk to MindFlock, hand it whole epics, and let reviews come back to the right session.",
    features: [
      {
        title: "Talk to MindFlock",
        body:
          "Say \"MindFlock, …\" or press Alt+M to drive the app by voice: open a dialog, start a session on a project, change a setting, or ask what a session is doing. It asks before anything destructive and never repeats back what you just did.",
      },
      {
        title: "A built-in voice",
        body:
          "Kokoro is a natural voice that runs on your machine. Install it from Settings → Voice; the assistant speaks with it.",
      },
      {
        title: "Whole epics, one lead",
        body:
          "A Shortcut source can take your epics too. Each one gets a single lead session that works your stories in it side by side, or one after another where one blocks another, with a pull request per story.",
      },
      {
        title: "Review rounds go back to work",
        body:
          "When a reviewer asks for changes on one of your PRs, the session that built it decides per request whether to do it, push back with a reply, or ask you.",
      },
      {
        title: "Verify says where, and never stalls silently",
        body:
          "A Verify stop now picks where to check (this branch or an environment like sandbox) and when it's ready. A check that can't go on tells you why, and a step only you can do comes to you.",
      },
      {
        title: "Timed todos",
        body:
          "Give a todo a time (\"call the bank tue 9am\") and it pops up then, with snooze.",
      },
    ],
  },
  {
    version: "0.13.1",
    date: "2026-11-09",
    big: false,
    headline: "Dictation that follows the whole sentence.",
    features: [
      {
        title: "Words heard in context",
        body:
          "When you dictate a message in several pauses, each part is now transcribed knowing what you already said, so fewer words come out wrong.",
      },
      {
        title: "A sharper English model",
        body:
          "English dictation now uses Whisper's English-only model. It makes about half as many mistakes on coding talk and is just as fast.",
      },
    ],
  },
  {
    version: "0.13.0",
    date: "2026-11-09",
    big: true,
    headline: "Voice that hears you right, and does more hands-free.",
    features: [
      {
        title: "Accurate words, instant commands",
        body:
          "Whisper now writes everything you dictate, while the fast Moonshine model listens only for commands like \"over\", stop and session names, so those still act the moment you say them.",
      },
      {
        title: "Scroll by voice",
        body:
          "Say \"scroll up\", \"page down\", \"scroll to the top\" or \"back to the bottom\" to move through a session's output, and \"more\" to keep going.",
      },
      {
        title: "Interrupt, go back, where am I",
        body:
          "\"Interrupt\" presses Escape in the session, \"go back\" returns to the session you were on, and \"where am I\" says which one is focused.",
      },
      {
        title: "Scratch that",
        body:
          "Say \"scratch that\" to take back just the last phrase instead of everything. \"Disregard\" still clears it all.",
      },
      {
        title: "The rail keeps up",
        body:
          "When you switch sessions, the list on the left scrolls to show the one you picked, and a voice switch makes its row blink once so you can spot it.",
      },
      {
        title: "What can I say?",
        body:
          "Ask \"what can I say\" for a cheat sheet of every voice command. It's also in the mic's right-click menu.",
      },
    ],
  },
  {
    version: "0.12.0",
    date: "2026-11-04",
    big: true,
    headline: "Steadier with many agents: they wait for memory instead of freezing the machine.",
    features: [
      {
        title: "Agents wait their turn for memory",
        body:
          "When memory is getting low, agents that start by themselves (workers, Intake, schedules, routes) wait in line and show \"Waiting for memory\", and starting one yourself asks first. Each agent also has its own memory limit, so one that runs away is stopped on its own instead of freezing everything.",
      },
      {
        title: "After a crash, sessions stay offline",
        body:
          "A session whose agent died stays Offline until you press Start, so a restart can't refill memory and crash again. Prompts sent to it wait on its queue.",
      },
      {
        title: "One name per session",
        body:
          "Renaming a session renames it everywhere — there's no hidden second name any more — and a copy is named after it with the next free number (api-fix → api-fix-2).",
      },
      {
        title: "Quieter, quicker voice",
        body:
          "Voice Lab starts only when something is spoken and stops when idle; dictation never wakes it, and speech recognition loads only while you listen. \"MindFlock\" wakes the mic faster and more reliably.",
      },
      {
        title: "The Sky opens on This session",
        body:
          "The Sky starts on the session you're on, fits its route to the window on every switch, and never pops the terminal open. Frames show their state at a glance: amber needs you, red halted.",
        action: { label: "Show me", run: "sky-tour" },
      },
    ],
  },
  {
    version: "0.11.0",
    date: "2026-11-03",
    big: true,
    headline: "The Sky: see where every piece of work is, and set the route it takes.",
    features: [
      {
        title: "The Sky",
        body:
          "A second view beside the Grid: a session's route drawn as a row of stops, with a bird on the stop where the work is now. It opens on This session; All shows every route at once, and Needs you lists what is waiting on you. Ctrl+Y switches between the Grid and the Sky.",
        action: { label: "Show me", run: "sky-tour" },
      },
      {
        title: "Saved routes",
        body:
          "Build a route once — the agent, its checks, your OK, the PR — and keep it on the shelf as a saved route. Run it on a session, on its own in a folder, from an Intake source or on a schedule.",
        action: { label: "Show me", run: "saved-routes" },
      },
      {
        title: "Behaviors on the route",
        body:
          "What the work should do in real use is a list of behaviors, each checked by the agent or by you. Verify is now a stop on the session's route, and you answer them on its card there instead of in a separate dialog.",
        action: { label: "Show me", run: "behaviors" },
      },
      {
        title: "Halt",
        body:
          "A stop that fails halts the route, so nothing ships past a failure: Retry it, Skip it, or Let the agent fix it, right on the stop. Halt here on a stop ahead makes the route halt before it until you press Carry on.",
      },
      {
        title: "Loops, side-by-side stops and workers",
        body:
          "Drag from a stop's out port back onto an earlier stop to repeat it; when a check sends the work back to the agent, the return wire says why (\"fixing 1/2\"). Stops can run side by side, and workers the session starts show up inside its route, as small outlines under its agent.",
        action: { label: "Show me", run: "sky-guide" },
      },
      {
        title: "Any agent, GitHub Copilot too",
        body:
          "GitHub Copilot is now one of the agents a session can run, alongside Claude, Codex and the others. Setup's first step asks which agent you use, then installs and signs in to that one.",
        action: { label: "Choose agents", run: "agents" },
      },
    ],
  },
  {
    version: "0.10.6",
    date: "2026-10-29",
    big: false,
    headline: "Ask for workers in one keystroke.",
    features: [
      {
        title: "Ask for workers",
        body:
          "Alt+G types a request for workers into the session's prompt; Flock mode keeps asking on every prompt, so a big task gets split without you writing it out.",
      },
      {
        title: "Invite with sessions",
        body: "An invite to another person can carry the sessions you want to share, and you can chat with them across the link.",
      },
    ],
  },
];
