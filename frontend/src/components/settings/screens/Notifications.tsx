/** Settings › Notifications (SPEC §9.3, T-065): two cards on ui/Card + ui/Row.
 *
 *   Where alerts go   The bell ("Always on", as text, not a locked switch) · This computer (the
 *                     browser's notifications, the shared addon API, synced
 *                     via "mf-notify-state") · Your phone › (the ntfy drill-
 *                     in: /api/notify/ntfy) · Show a card when asked
 *   What sends one    "The bell always lists everything" + the matrix: the
 *                     server's 8 groups (addons/notify.py NOTIFY_GROUPS) ×
 *                     This computer / Phone, and iPhone app (the `app`
 *                     channel) once a phone with the app is paired or the
 *                     push relay address is set; then one line names the
 *                     cards no rule covers. A cell is on, off or "2 of 6";
 *                     a channel that is off is greyed with its own Set up….
 *                     Each group opens to its events, each with the same
 *                     two switches and its default. More options: count a
 *                     question at the end of a reply, and the phone's two
 *                     delivery switches.
 *
 * 42 rule switches became 8 rows; none is lost: a group's switch is POST
 * /api/notify/groups/<id> for one channel, a rule's is POST
 * /api/notify/rules/<id>, and a rule a 0.24 settings file saved keeps its
 * effect on both channels (tests/unit/test_notify_groups.py). `enabled` on a
 * rule is This computer's switch, which the addon, the toasts and the tab
 * badge read as before; `phone` is the ntfy push's, `app` the iPhone app's.
 * The app's switches stay usable while its notifications are not set up:
 * a rule turned off everywhere is off for the app too, before it ever sends.
 *
 * The drill-ins (a group, Your phone) open inside this screen with a way
 * back; the page's crumb and the URL stay on Notifications. */

import { useCallback, useEffect, useRef, useState, type KeyboardEvent } from "react";
import { api } from "../../../api/client";
import { toast } from "../../../lib/toast";
import { relTime } from "../../../lib/format";
import { queryClient } from "../../../state/queries";
import { useNotifyConfig } from "../../../state/runs";
import { listPhones, type PairedPhone } from "../../../api/phones";
import { getPushStatus, type PushStatus } from "../../../api/phonePush";
import { SECRET_MASK } from "../useSettings";
import type { ScreenProps } from "../SettingsDialog";
import { revealInSettings } from "../../palette/settingsSearch";
import { DRILL_EVENT } from "../../../lib/settingsSearch";
import { flashSaved } from "../savedCue";
import { InfoTip } from "../../InfoTip";
import { Icon } from "../../../icons";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { Field } from "../../ui/Field";
import { Row } from "../../ui/Row";
import { Switch } from "../../ui/Switch";
import {
  AGENT_WORDS_LABEL,
  ANNOUNCE_TIP,
  ASK_POPUP_HINT,
  ASK_POPUP_LABEL,
  ASK_POPUP_SHORT,
  BELL_LINE,
  CHANNELS,
  MORE_SUMMARY,
  NO_RULE_LINE,
  NEEDS_INPUT_EXTRA,
  PROSE_QUESTIONS_HINT,
  PROSE_QUESTIONS_LABEL,
  PROSE_QUESTIONS_SHORT,
  agentWordsHint,
  cellLabel,
  lockedCellLabel,
  lockedNote,
  cellState,
  channelOffWhy,
  groupRules,
  matrixChannels,
  nextCellValue,
  partialWords,
  ruleChanged,
  ruleCopy,
  ruleDefault,
  ruleOnFor,
  showAppColumn,
  type Channel,
  type ChannelCol,
  type RuleGroup,
  type RuleLike,
} from "./notifyCopy";
import { saveAskPopup, saveProseQuestions, useAskPopup, useProseQuestions } from "../../../lib/ask";
import "./notifications.css";

const NOTIFY_KEY = "mindflock.notify.enabled";

interface NotifApi {
  state?: () => string;
  enable?: () => Promise<void> | void;
  disable?: () => void;
  refreshRules?: () => void;
  unavailableReason?: string;
}

function notifApi(): NotifApi | null {
  const w = window as unknown as { mindflockAddons?: { notify?: NotifApi } };
  return w.mindflockAddons?.notify || null;
}

function notifState(): string {
  const a = notifApi();
  if (a && typeof a.state === "function") return a.state();
  if (!("Notification" in window)) return "unsupported";
  if (Notification.permission === "denied") return "blocked";
  try {
    return localStorage.getItem(NOTIFY_KEY) === "1" ? "on" : "off";
  } catch {
    return "off";
  }
}

/** GET /api/notify/config as this screen reads it. */
interface NotifyConfigView {
  rules?: RuleLike[];
  groups?: Array<{ id: string; label: string }>;
  policies?: DeliveryPolicy[];
}

/** Save a rule or group switch; the answer is the rules' new state, put in
 * the shared query at once so the matrix and the bell agree. */
export async function saveRules(path: string, body: { enabled: boolean; channel?: Channel }, from: Element | null, words: string): Promise<boolean> {
  const row = from;
  try {
    const r = await api<{ rules?: RuleLike[] }>(path, { json: body });
    if (r?.rules) queryClient.setQueryData<NotifyConfigView>(["notify-config"], (old) => ({ ...(old || {}), rules: r.rules }));
    notifApi()?.refreshRules?.();
    void queryClient.invalidateQueries({ queryKey: ["notify-config"] });
    // "✓ Saved" by the row, like every other save in Settings.
    if (!row || !flashSaved(row)) toast(words);
    return true;
  } catch {
    toast("Save failed: " + words);
    return false;
  }
}

/** A rule's registry id: `notifications.rule.<rule id>`, its row's id. */
const RULE_ROW = "notifications.rule.";

export function Notifications({ gotoScreen }: ScreenProps) {
  const [state, setState] = useState(notifState());
  // The rule switches come from the shared notify-config query (state/runs.ts)
  // the bell and the toasts already read.
  const config = useNotifyConfig();
  const data = config.data as NotifyConfigView | undefined;
  const rules = data ? data.rules || [] : null;
  const rulesError = config.isError && !data;
  // The phone push's delivery switches (backend addons/notify.py
  // DELIVERY_POLICIES): quiet while you're looking, phone only when away.
  const policies = (data?.policies || []).filter((p) => p && typeof p.id === "string");
  const labels = Object.fromEntries((data?.groups || []).map((g) => [g.id, g.label]));
  const groups = rules ? groupRules(rules, labels) : null;
  // Phone push on/off for "Where alerts go" and the matrix's Phone column;
  // the phone drill-in reports every save it makes, so they never disagree.
  const [phoneOn, setPhoneOn] = useState<boolean | null>(null);
  const [phoneTopic, setPhoneTopic] = useState("");
  const notePhone = useCallback((v: NtfyView) => {
    setPhoneOn(!!v.enabled);
    setPhoneTopic(v.topic || "");
  }, []);
  useEffect(() => {
    let live = true;
    api<NtfyView>("/api/notify/ntfy")
      .then((v) => live && notePhone(v))
      .catch(() => live && setPhoneOn(false));
    return () => {
      live = false;
    };
  }, [notePhone]);

  // The iPhone app's column: shown once a phone with the app is paired or
  // the relay address is set (notifyCopy showAppColumn); its head greys
  // while the app's notifications can't go. Either read failing (a guest,
  // an older server) leaves the column out, as before.
  const [appPhones, setAppPhones] = useState<PairedPhone[] | null>(null);
  const [push, setPush] = useState<PushStatus | null>(null);
  useEffect(() => {
    let live = true;
    listPhones()
      .then((r) => live && setAppPhones(r.phones || []))
      .catch(() => live && setAppPhones([]));
    getPushStatus()
      .then((r) => live && setPush(r))
      .catch(() => live && setPush(null));
    return () => {
      live = false;
    };
  }, []);
  const withApp = showAppColumn(appPhones, push);
  const channels = matrixChannels(withApp);
  const appOn = push ? push.on && push.relay_set : null;

  useEffect(() => {
    const paint = () => setState(notifState());
    document.addEventListener("mf-notify-state", paint);
    return () => document.removeEventListener("mf-notify-state", paint);
  }, []);

  // "" (the two cards), "phone" (Your phone), or a group id.
  const [drill, setDrill] = useState("");
  const open = (to: string) => {
    setDrill(to);
    document.getElementById("settings-screens")?.scrollTo?.({ top: 0 });
  };
  const back = () => open("");
  // Search lands on a row of a drill-in by opening it first (lib/
  // settingsSearch DRILL_EVENT): Your phone's rows, and a rule's row (in
  // the group that holds it), are drawn only there.
  const groupsRef = useRef<typeof groups>(null);
  groupsRef.current = groups;
  useEffect(() => {
    const onDrill = (e: Event) => {
      const { drill: to, row } = (e as CustomEvent<{ drill?: string; row?: string }>).detail || {};
      const rule = row?.startsWith(RULE_ROW) ? row.slice(RULE_ROW.length) : "";
      const target = to === "phone" ? to : rule ? groupsRef.current?.find((g) => g.rules.some((r) => r.id === rule))?.id : undefined;
      if (target) setDrill((d) => (d === target ? d : target));
    };
    document.addEventListener(DRILL_EVENT, onDrill);
    return () => document.removeEventListener(DRILL_EVENT, onDrill);
  }, []);

  // "Set up" presses: the phone drill-in saves a topic on the first one, so
  // what the person subscribes to is the topic MindFlock will send to.
  const [setupTick, setSetupTick] = useState(0);
  const showPhone = () => {
    setSetupTick((n) => n + 1);
    open("phone");
  };

  const usable = state === "on" || state === "off";
  const turnComputer = async (on: boolean) => {
    const a = notifApi();
    if (!a || typeof a.enable !== "function") {
      setState(notifState());
      return;
    }
    if (on) await a.enable();
    else a.disable?.();
    setState(notifState());
  };
  // The This computer column's Set up…: turn alerts on here, or show the row
  // that says why they can't be.
  const setUpComputer = () => {
    if (state === "off") void turnComputer(true);
    else revealInSettings("#notif-browser-row");
  };

  const whyOff = (ch: Channel) => channelOffWhy(ch, state, phoneOn, appOn);
  // The app column's Set up… is Settings › Your phone, where its state is.
  const setUpApp = () => {
    gotoScreen("mobile");
    revealInSettings("#phone-push");
  };
  const setUp = (ch: Channel) => (ch === "phone" ? showPhone() : ch === "app" ? setUpApp() : setUpComputer());

  if (drill === "phone")
    return (
      <div className="notif-drill" data-drill="phone">
        <BackTo onBack={back} />
        <Ntfy onChange={notePhone} setup={setupTick} />
      </div>
    );

  const drilled = drill && groups ? groups.find((g) => g.id === drill) : undefined;
  if (drilled)
    return (
      <div className="notif-drill" data-drill={drilled.id}>
        <BackTo onBack={back} />
        <GroupDrill group={drilled} whyOff={whyOff} onSetUp={setUp} gotoScreen={gotoScreen} channels={channels} />
      </div>
    );

  const status =
    state === "unsupported"
      ? notifApi()?.unavailableReason ||
        (window.isSecureContext ? "This browser can't show notifications" : "Needs a secure address (HTTPS or localhost)")
      : state === "blocked"
        ? "Blocked for this site. Allow it in the browser's site settings"
        : state === "on"
          ? "On: alerts pop up here, even with MindFlock in the background"
          : "Off: turn on to get pop-up alerts on this computer";

  return (
    <>
      <Card title="Where alerts go" id="notif-channels">
        <Row id="notif-bell" label="The bell" help="Lists everything, always">
          <span className="notif-always">Always on</span>
        </Row>
        <Row id="notif-browser-row" setting="browser.desktop_alerts" label="This computer" help={status} chips={["This browser"]}>
          <Switch id="notif-browser-toggle" checked={state === "on"} disabled={!usable} onChange={(on) => void turnComputer(on)} />
        </Row>
        <Row
          id="notif-phone-row"
          setting="notifications.ntfy_enabled"
          label="Your phone"
          help={phoneOn ? "On: pushes through ntfy" + (phoneTopic ? " · topic " + phoneTopic : "") : "Pushes through the free ntfy app, even with MindFlock closed"}
        >
          <Button size="sm" variant="quiet" id="notif-phone-setup" onClick={showPhone}>
            {phoneOn ? "Change" : "Set up…"}
            <Icon name="chev-r" size={12} />
          </Button>
        </Row>
        <AskPopupRow />
      </Card>
      <Card
        title="What sends one"
        sub={BELL_LINE}
        id="notif-rules-list"
        more={{
          summary: MORE_SUMMARY,
          children: (
            <>
              <ProseQuestionsRow />
              {/* When the phone stays quiet: the push's two delivery switches. */}
              {policies.map((p) => (
                <PolicyRow key={p.id} policy={p} />
              ))}
            </>
          ),
        }}
      >
        {rulesError ? (
          <Row label="Couldn't load the alert list" help="Close Settings and open it again" />
        ) : groups === null ? (
          <Row label="Loading…" />
        ) : !groups.length ? (
          <Row label="No alerts to choose from" />
        ) : (
          <>
            <ColumnHead first="Group" whyOff={whyOff} onSetUp={setUp} channels={channels} />
            {groups.map((g) => (
              <GroupRow key={g.id} group={g} whyOff={whyOff} onOpen={() => open(g.id)} channels={channels} />
            ))}
          </>
        )}
      </Card>
      {withApp && groups?.length ? (
        <p className="set-hint" id="notif-app-norule">
          {NO_RULE_LINE}
        </p>
      ) : null}
    </>
  );
}

/** "‹ Notifications": the way back from a drill-in. */
function BackTo({ onBack }: { onBack(): void }) {
  return (
    <Button size="sm" variant="quiet" icon="chev-l" className="notif-back" id="notif-back" onClick={onBack}>
      Notifications
    </Button>
  );
}

/** Whether a channel's switches can't be pressed: This computer and Phone
 * while off. The iPhone app's never: its rules can be chosen before its
 * notifications are set up. */
function locked(ch: Channel, whyOff: (ch: Channel) => string): boolean {
  return ch !== "app" && !!whyOff(ch);
}

/** Three columns, not two: the class that widens the grid. */
const appCols = (channels: ReadonlyArray<ChannelCol>) => (channels.length > 2 ? " has-app" : "");

/** The matrix's head: the first column's word, then This computer, Phone
 * and (when shown) iPhone app, each with its own Set up… while that channel
 * is off. */
export function ColumnHead({
  first,
  whyOff,
  onSetUp,
  channels = CHANNELS,
}: {
  first: string;
  whyOff(ch: Channel): string;
  onSetUp(ch: Channel): void;
  channels?: ReadonlyArray<ChannelCol>;
}) {
  // While a column is off, one line says why its switches are drawn off and
  // how to turn it on (judge 7 daily 6).
  const note = lockedNote(channels.filter((c) => locked(c.id, whyOff)).map((c) => c.label));
  return (
    <>
      <div className={"notif-mx-head" + appCols(channels)} role="presentation">
        <span className="notif-mx-first">{first}</span>
        {channels.map((c) => {
          const why = whyOff(c.id);
          return (
            <span key={c.id} className={"notif-mx-col" + (why ? " is-off" : "")} data-channel={c.id} title={why || undefined}>
              <span>{c.label}</span>
              {why ? (
                <Button size="sm" variant="quiet" className="notif-mx-setup" data-setup={c.id} onClick={() => onSetUp(c.id)}>
                  Set up…
                </Button>
              ) : null}
            </span>
          );
        })}
      </div>
      {note ? (
        <p className="notif-mx-note" data-locked-note="">
          {note}
        </p>
      ) : null}
    </>
  );
}

/** One matrix row: the group (opens its events) and a switch per channel. */
export function GroupRow({
  group,
  whyOff,
  onOpen,
  channels = CHANNELS,
}: {
  group: RuleGroup<RuleLike>;
  whyOff(ch: Channel): string;
  onOpen(): void;
  channels?: ReadonlyArray<ChannelCol>;
}) {
  const [busy, setBusy] = useState<Channel | "">("");
  return (
    <Row
      id={"notifications.group." + group.id}
      className={"notif-mx-row" + appCols(channels)}
      label={
        <button type="button" className="notif-mx-open" data-group={group.id} onClick={onOpen}>
          {group.title}
          <span className="notif-mx-count">· {group.rules.length}</span>
          <Icon name="chev-r" size={12} />
        </button>
      }
      help={group.help}
    >
      {channels.map((c) => {
        const cell = cellState(group.rules, c.id);
        // A column that can't be used yet: drawn off, with why and how on
        // the cell; what was chosen stays saved (data-state) for when it is.
        const off = locked(c.id, whyOff);
        return (
          <span key={c.id} className={"notif-mx-cell" + (off ? " is-locked" : "")} data-channel={c.id} data-state={cell.state} title={off ? whyOff(c.id) : undefined}>
            <Switch
              checked={!off && cell.state === "on"}
              className={!off && cell.state === "partial" ? "notif-mixed" : undefined}
              disabled={off || busy === c.id}
              label={off ? lockedCellLabel(group.title, c.label, whyOff(c.id)) : cellLabel(group.title, c.id, cell)}
              onChange={async () => {
                const want = nextCellValue(cell);
                const row = document.getElementById("notifications.group." + group.id);
                setBusy(c.id);
                await saveRules(
                  `/api/notify/groups/${encodeURIComponent(group.id)}`,
                  { enabled: want, channel: c.id },
                  row,
                  (want ? "On: " : "Off: ") + group.title + " on " + c.label
                );
                setBusy("");
              }}
            />
            {!off && cell.state === "partial" ? <span className="notif-mx-part">{partialWords(cell)}</span> : null}
          </span>
        );
      })}
    </Row>
  );
}

/** A group's events, each with a switch per channel and its default. */
export function GroupDrill({
  group,
  whyOff,
  onSetUp,
  gotoScreen,
  channels = CHANNELS,
}: {
  group: RuleGroup<RuleLike>;
  whyOff(ch: Channel): string;
  onSetUp(ch: Channel): void;
  gotoScreen: ScreenProps["gotoScreen"];
  channels?: ReadonlyArray<ChannelCol>;
}) {
  return (
    <Card title={group.title} sub={group.help} id={"notif-group-" + group.id}>
      {group.id === "computer" ? (
        // People look for "the long-command warning" here (the settings
        // sweep's first-click test): the switches below are only its alert,
        // the warning itself is General's.
        <Row id="notif-long-command-pointer" label="When a command counts as long" help="These switch the alerts. The minutes are set in General">
          <Button
            size="sm"
            variant="quiet"
            data-goto-screen="general"
            onClick={() => {
              gotoScreen("general");
              revealInSettings("#general-long-command");
            }}
          >
            Open
          </Button>
        </Row>
      ) : null}
      <ColumnHead first="Event" whyOff={whyOff} onSetUp={onSetUp} channels={channels} />
      {group.rules.map((rule) => (
        <RuleRow key={rule.id} rule={rule} whyOff={whyOff} channels={channels} />
      ))}
    </Card>
  );
}

function RuleRow({ rule, whyOff, channels }: { rule: RuleLike; whyOff(ch: Channel): string; channels: ReadonlyArray<ChannelCol> }) {
  // Never the server's body: that is the notification's own template text
  // ("{detail}"), not a description (notifyCopy.ts).
  const { label, desc } = ruleCopy(rule);
  const rowId = RULE_ROW + rule.id;
  const help = rule.id === "needs_input" ? [desc, NEEDS_INPUT_EXTRA].filter(Boolean).join(" ") : desc;
  return (
    <Row
      id={rowId}
      className={"notif-mx-row" + appCols(channels)}
      label={label}
      help={help}
      default={ruleDefault(rule)}
      chips={ruleChanged(rule, channels.length > 2) ? ["changed"] : undefined}
    >
      {channels.map((c) => {
        const on = ruleOnFor(rule, c.id);
        const off = locked(c.id, whyOff);
        return (
          <span key={c.id} className={"notif-mx-cell" + (off ? " is-locked" : "")} data-channel={c.id} data-rule={rule.id} title={off ? whyOff(c.id) : undefined}>
            <Switch
              checked={!off && on}
              disabled={off}
              label={off ? lockedCellLabel(label, c.label, whyOff(c.id)) : label + " on " + c.label}
              onChange={(want) => {
                const row = document.getElementById(rowId);
                void saveRules(`/api/notify/rules/${encodeURIComponent(rule.id)}`, { enabled: want, channel: c.id }, row, (want ? "On: " : "Off: ") + label + " on " + c.label);
              }}
            />
          </span>
        );
      })}
    </Row>
  );
}

/* --------------------------------------------------------------------------
 * Your phone › — the ntfy drill-in.
 *
 * Why a place of its own rather than another rule switch: it's a *delivery
 * channel*, not a trigger. The matrix decides WHAT notifies you; This
 * computer and the phone decide WHERE. ntfy is the one that works with
 * MindFlock closed, since the push happens server-side.
 * ------------------------------------------------------------------------ */
interface NtfyView {
  enabled?: boolean;
  server?: string;
  server_default?: string;
  topic?: string;
  has_token?: boolean;
  click_url?: string;
  /** Pocket mode: the agent's words in push bodies (default on). */
  agent_words?: boolean;
  configured?: boolean;
  active?: boolean;
  public_server?: boolean;
  subscribe_url?: string;
  qr_svg?: string | null;
  suggested_topic?: string;
  last?: { ts?: number; ok?: boolean; error?: string };
  note?: string;
}

/** Why "Send a test" can't run yet ("" when it can). */
export function ntfyTestBlocked(topic: string, testing: boolean): string {
  if (testing) return "";
  return topic.trim() ? "" : "Needs a topic first: press Generate.";
}

/** The Send a test row's help: why it waits, the verdict of the last
 * press, the last push, or what it does. */
export function testLine(blocked: string, verdict: { ok: boolean; text: string } | null, last: { ts?: number; ok?: boolean; error?: string }): string {
  if (blocked) return blocked;
  if (verdict) return verdict.text;
  if (last.ts) return last.ok ? "Last push sent " + relTime(last.ts) : "Last push failed: " + (last.error || "no answer");
  return "One push to the topic above";
}

function Ntfy({ onChange, setup = 0 }: { onChange?(v: NtfyView): void; setup?: number } = {}) {
  const [view, setView] = useState<NtfyView | null>(null);
  const [failed, setFailed] = useState(false);
  // Text fields are uncontrolled between saves (same flow as SettingField):
  // seeded from the server view, committed on blur/Enter.
  const [server, setServer] = useState("");
  const [topic, setTopic] = useState("");
  const [token, setToken] = useState("");
  const [click, setClick] = useState("");
  const [testing, setTesting] = useState(false);
  const [verdict, setVerdict] = useState<{ ok: boolean; text: string } | null>(null);

  const changeRef = useRef(onChange);
  changeRef.current = onChange;
  const apply = useCallback((v: NtfyView) => {
    setView(v);
    changeRef.current?.(v);
    setServer(v.server || "");
    setTopic(v.topic || "");
    setClick(v.click_url || "");
    setToken(""); // never populated with the stored secret
    if (v.note) toast(v.note);
  }, []);

  const load = useCallback(async () => {
    try {
      apply(await api<NtfyView>("/api/notify/ntfy"));
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, [apply]);

  useEffect(() => {
    load();
  }, [load]);

  /** Persist a patch; on rejection show why and re-sync from the server. */
  const save = useCallback(
    async (patch: Record<string, unknown>, from?: Element | null) => {
      try {
        apply(await api<NtfyView>("/api/notify/ntfy", { json: patch }));
        // A save with no row of its own (or one gone from the screen) still
        // says so: the toast is the fallback, never silence.
        if (!from || !flashSaved(from)) toast("Saved");
      } catch (err) {
        toast((err as Error).message || "Couldn't save the ntfy settings");
        load();
      }
    },
    [apply, load]
  );

  // "Set up" (the Your phone row, the Phone column): with no topic saved yet,
  // generate one AND save it, once per press. The topic used to be only a
  // placeholder — a new random one on every visit — so a person could
  // subscribe to a name MindFlock never sends to.
  const setupSeen = useRef(0);
  useEffect(() => {
    if (!setup || setup === setupSeen.current || !view) return;
    setupSeen.current = setup;
    if (view.topic || !view.suggested_topic) return;
    setTopic(view.suggested_topic);
    void save({ topic: view.suggested_topic }, document.getElementById("ntfy-topic"));
  }, [setup, view, save]);

  if (failed)
    return (
      <Card title="Your phone">
        <Row label="Couldn't load the phone alert settings" help="Close Settings and open it again" />
      </Card>
    );
  if (!view)
    return (
      <Card title="Your phone">
        <Row label="Loading…" />
      </Card>
    );

  const on = !!view.enabled;
  const last = view.last || {};
  const testBlocked = ntfyTestBlocked(topic, testing);
  const enter = (e: KeyboardEvent<HTMLInputElement>) => e.key === "Enter" && (e.target as HTMLInputElement).blur();

  return (
    <>
      <Card title="Your phone" sub="Install the free ntfy app, subscribe to the topic, send a test, then turn this on" id="notif-phone">
        <Row id="ntfy-row" label="Send alerts to my phone" help="Works even with MindFlock closed">
          <Switch
            id="ntfy-toggle"
            checked={on}
            onChange={(want) =>
              save(
                {
                  enabled: want,
                  // Send the typed-but-uncommitted topic too, so flipping the
                  // switch right after typing one doesn't fail validation.
                  topic: topic.trim(),
                  server: server.trim(),
                },
                document.getElementById("ntfy-toggle")
              )
            }
          />
        </Row>
        <Row id="ntfy-topic-row" setting="notifications.ntfy_topic" label="Topic" help="A long random name: on the public server it keeps strangers out">
          <Field
            id="ntfy-topic"
            className="set-text"
            value={topic}
            autoComplete="off"
            spellCheck={false}
            // Never the suggested name as grey text: it changed on every visit
            // and was never saved. "Set up" / Generate save a real one.
            placeholder="press Generate"
            onChange={setTopic}
            onBlur={(e) => topic.trim() !== (view.topic || "") && save({ topic: topic.trim() }, e.currentTarget)}
            onKeyDown={enter}
          />
          <Button
            size="sm"
            id="ntfy-generate"
            title="Use a long random topic name — on the public server the topic name is the only thing keeping strangers out"
            onClick={(e) => {
              // The server supplies the random name (crypto-strength, and the
              // same charset ntfy accepts); every response carries a fresh one.
              const fresh = view.suggested_topic;
              if (!fresh) return;
              setTopic(fresh);
              save({ topic: fresh }, e.currentTarget);
            }}
          >
            Generate
          </Button>
        </Row>
        <Row id="ntfy-server-row" setting="notifications.ntfy_server" label="Server" help="Leave as it is for the public server, or point at your own">
          <Field
            id="ntfy-server"
            className="set-text"
            value={server}
            autoComplete="off"
            spellCheck={false}
            placeholder={view.server_default || "https://ntfy.sh"}
            onChange={setServer}
            onBlur={(e) => server.trim() !== (view.server || "") && save({ server: server.trim() }, e.currentTarget)}
            onKeyDown={enter}
          />
        </Row>
        <Row id="ntfy-token-row" setting="notifications.ntfy_token" label="Access token" help="Only for a protected topic. Blank keeps the saved one">
          <Field
            id="ntfy-token"
            className="set-text"
            type="password"
            value={token}
            autoComplete="off"
            placeholder={view.has_token ? SECRET_MASK + " (saved)" : "only for a protected topic"}
            onChange={setToken}
            onBlur={(e) => token && save({ token }, e.currentTarget)}
            onKeyDown={enter}
          />
          {/* Blanking the field means "keep" (the app-wide secret convention), so
              without this there is no way back to having no token at all — and a
              wrong token is worse than none: ntfy 401s a bad credential on a
              topic that needs no credential. */}
          {view.has_token ? (
            <Button
              size="sm"
              variant="quiet"
              id="ntfy-token-clear"
              title="Remove the saved access token — most public topics need none"
              onClick={(e) => {
                setToken("");
                save({ clear_token: true }, e.currentTarget);
              }}
            >
              Clear
            </Button>
          ) : null}
        </Row>
        <Row id="ntfy-click-row" setting="notifications.ntfy_click_url" label="Tapping opens" help="The link a tapped alert opens. Never put a token in it">
          <Field
            id="ntfy-click"
            className="set-text"
            value={click}
            autoComplete="off"
            spellCheck={false}
            placeholder="optional link"
            onChange={setClick}
            onBlur={(e) => click.trim() !== (view.click_url || "") && save({ click_url: click.trim() }, e.currentTarget)}
            onKeyDown={enter}
          />
        </Row>
        {/* Pocket mode: the push body carries the agent's own words — a finished
            turn's spoken line, a dialog's question — so a phone that reads
            notifications aloud says something useful while it stays in a
            pocket. Saved through the same view as the fields above. */}
        <Row id="ntfy-agent-words-row" setting="notifications.ntfy_agent_words" label={AGENT_WORDS_LABEL} help={agentWordsHint(!!view.public_server)}>
          <Switch
            id="ntfy-agent-words"
            checked={view.agent_words !== false}
            onChange={(want) => save({ agent_words: want }, document.getElementById("ntfy-agent-words"))}
          />
        </Row>
        {/* The verdict, or why it waits, is the row's help: one place. */}
        <Row id="ntfy-test-row" label="Send a test" help={testLine(testBlocked, verdict, last)}>
          <Button
            size="sm"
            id="ntfy-test"
            disabled={testing || !!testBlocked}
            title={testBlocked || undefined}
            onClick={async () => {
              setTesting(true);
              setVerdict(null);
              try {
                const r = await api<{ ok?: boolean; error?: string }>("/api/notify/ntfy/test", {
                  json: {
                    server: server.trim(),
                    topic: topic.trim(),
                    token: token || undefined,
                    click_url: click.trim(),
                  },
                });
                setVerdict(r?.ok ? { ok: true, text: "Sent — check your phone." } : { ok: false, text: r?.error || "The push failed." });
              } catch (err) {
                setVerdict({ ok: false, text: (err as Error).message || "The push failed." });
              }
              setTesting(false);
            }}
          >
            {testing ? "Sending…" : "Send a test"}
          </Button>
        </Row>
      </Card>
      <p className="set-hint" id="ntfy-announce-tip">
        {ANNOUNCE_TIP}
      </p>
      {view.qr_svg && (
        <>
          {/* Server-generated segno SVG (trusted), same renderer as Settings → Your phone. */}
          <div id="ntfy-qr" className="qr-card" dangerouslySetInnerHTML={{ __html: view.qr_svg }} />
          <p className="set-hint">
            Scan this in the ntfy app to subscribe, or open{" "}
            <a href={view.subscribe_url} target="_blank" rel="noopener noreferrer">
              {view.subscribe_url}
            </a>
            .
          </p>
        </>
      )}
      {on && view.public_server && (
        <p className="ntfy-warning" id="ntfy-public-warning">
          You're using the public <code>ntfy.sh</code> server: your session titles travel through it, and{" "}
          <strong>anyone who knows the topic name can read them</strong> (or send you fakes). Keep a long random topic — or
          self-host ntfy and point the Server field at it.
        </p>
      )}
    </>
  );
}

/** Whether a question in plain words counts at all (lib/ask.ts,
 * `notifications.prose_questions`, off by default), saved the same way. */
function ProseQuestionsRow() {
  const on = useProseQuestions();
  const [busy, setBusy] = useState(false);
  return (
    <Row
      id="notif-prose-row"
      label={
        <>
          {PROSE_QUESTIONS_LABEL}
          <InfoTip>{PROSE_QUESTIONS_HINT}</InfoTip>
        </>
      }
      help={PROSE_QUESTIONS_SHORT}
    >
      <Switch
        id="notif-prose-questions"
        checked={on}
        disabled={busy}
        onChange={async (want) => {
          const row = document.getElementById("notif-prose-row");
          setBusy(true);
          try {
            await saveProseQuestions(want);
            if (!flashSaved(row)) toast(want ? "Questions in plain words count" : "Only real prompts count");
          } catch {
            toast("Save failed: questions in plain words");
          } finally {
            setBusy(false);
          }
        }}
      />
    </Row>
  );
}

/** The ask card's switch (lib/ask.ts, `notifications.ask_popup`): read from
 * and written to the notification settings view, like the ntfy fields. */
function AskPopupRow() {
  const on = useAskPopup();
  const [busy, setBusy] = useState(false);
  return (
    <Row
      id="notif-ask-row"
      label={
        <>
          {ASK_POPUP_LABEL}
          <InfoTip>{ASK_POPUP_HINT}</InfoTip>
        </>
      }
      help={ASK_POPUP_SHORT}
    >
      <Switch
        id="notif-ask-popup"
        checked={on}
        disabled={busy}
        onChange={async (want) => {
          const row = document.getElementById("notif-ask-row");
          setBusy(true);
          try {
            await saveAskPopup(want);
            if (!flashSaved(row)) toast(want ? "Asks show a card" : "Asks stay in the bell");
          } catch {
            toast("Save failed: the ask card");
          } finally {
            setBusy(false);
          }
        }}
      />
    </Row>
  );
}

/** One phone-push delivery switch (GET /api/notify/config `policies`). */
export interface DeliveryPolicy {
  id: string;
  label: string;
  description: string;
  enabled: boolean;
}

function PolicyRow({ policy }: { policy: DeliveryPolicy }) {
  const [on, setOn] = useState(policy.enabled !== false);
  const rowId = "notif-policy-" + policy.id;
  return (
    <Row id={rowId} label={policy.label} help={policy.description} chips={["Phone"]}>
      <Switch
        checked={on}
        onChange={async (want) => {
          const row = document.getElementById(rowId);
          setOn(want);
          try {
            await api(`/api/notify/policies/${encodeURIComponent(policy.id)}`, { json: { enabled: want } });
            void queryClient.invalidateQueries({ queryKey: ["notify-config"] });
            if (!flashSaved(row)) toast((want ? "On: " : "Off: ") + policy.label);
          } catch {
            setOn(!want);
            toast("Save failed: " + policy.label);
          }
        }}
      />
    </Row>
  );
}
