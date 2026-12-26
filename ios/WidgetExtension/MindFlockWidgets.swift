import ActivityKit
import SwiftUI
import WidgetKit

/// The widgets and the Live Activity (T-158). They draw only what the app
/// group holds: the summary the app or the notification service last kept
/// (`SummaryStore`), the person's Lock Screen choice (`LockScreenStore`) and,
/// for the Live Activity, the pairing keys in the shared Keychain group. They
/// call no computer themselves.
@main
struct MindFlockWidgets: WidgetBundle {
    var body: some Widget {
        NeedsYouWidget()
        FlockWidget()
        LockCountWidget()
        LockInlineWidget()
        FollowActivityWidget()
    }
}

struct GlanceEntry: TimelineEntry {
    let date: Date
    let summary: FlockSummary?
    let policy: LockScreenPolicy
}

/// One entry for now and one for the moment the numbers stop being fresh, so
/// an old number is never drawn as a current one.
struct GlanceProvider: TimelineProvider {
    func placeholder(in context: Context) -> GlanceEntry {
        GlanceEntry(date: Date(), summary: nil, policy: LockScreenPolicy())
    }

    func getSnapshot(in context: Context, completion: @escaping (GlanceEntry) -> Void) {
        completion(GlanceEntry(date: Date(), summary: SummaryStore().current, policy: LockScreenStore().policy))
    }

    func getTimeline(in context: Context, completion: @escaping (Timeline<GlanceEntry>) -> Void) {
        let now = Date()
        let summary = SummaryStore().current
        let policy = LockScreenStore().policy
        var entries = [GlanceEntry(date: now, summary: summary, policy: policy)]
        if let s = summary, s.isFresh(now: now) {
            entries.append(GlanceEntry(date: s.at.addingTimeInterval(FlockSummary.freshFor + 1), summary: s, policy: policy))
        }
        // The app and the notification service reload the timelines when
        // they hear something; this is only the fallback.
        completion(Timeline(entries: entries, policy: .after(now.addingTimeInterval(30 * 60))))
    }
}

enum GlanceLinks {
    static func needsYou(_ s: FlockSummary?, card: String? = nil) -> URL {
        var c = URLComponents()
        c.scheme = "mindflock"
        c.host = "needs-you"
        if let card { c.path = "/" + card }
        if let id = s?.computerID { c.queryItems = [URLQueryItem(name: "computer", value: id)] }
        return c.url ?? URL(string: "mindflock://needs-you")!
    }
}

struct NeedsYouWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "needs-you", provider: GlanceProvider()) { e in
            NeedsYouSmallView(summary: e.summary, policy: e.policy, now: e.date)
                .containerBackground(for: .widget) { Color("Background") }
                .widgetURL(GlanceLinks.needsYou(e.summary,
                                                card: e.policy.choice == .sessionAndHeadline ? e.summary?.top?.cardID : nil))
        }
        .configurationDisplayName("Needs you")
        .description("How many need you, and the question on top.")
        .supportedFamilies([.systemSmall])
    }
}

struct FlockWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "flock", provider: GlanceProvider()) { e in
            FlockMediumView(summary: e.summary, policy: e.policy, now: e.date)
                .containerBackground(for: .widget) { Color("Background") }
                .widgetURL(GlanceLinks.needsYou(e.summary))
        }
        .configurationDisplayName("Your flock")
        .description("Incoming, on routes and need you, with your usage.")
        .supportedFamilies([.systemMedium])
    }
}

struct LockCountWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "lock-count", provider: GlanceProvider()) { e in
            ZStack {
                AccessoryWidgetBackground()
                NeedsYouCircularView(summary: e.summary, now: e.date)
            }
            .containerBackground(for: .widget) { Color.clear }
            .widgetURL(GlanceLinks.needsYou(e.summary))
        }
        .configurationDisplayName("Need you")
        .description("How many need you. Numbers only.")
        .supportedFamilies([.accessoryCircular])
    }
}

struct LockInlineWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "lock-inline", provider: GlanceProvider()) { e in
            Text(GlanceWords.inline(e.summary, now: e.date))
                .containerBackground(for: .widget) { Color.clear }
                .widgetURL(GlanceLinks.needsYou(e.summary))
        }
        .configurationDisplayName("Need you, in a line")
        .description("“3 need you” and when. Numbers only.")
        .supportedFamilies([.accessoryInline])
    }
}

/// Opens a Live Activity's two sealed notes on every draw
/// (relay/CONTRACT.md §3.4). Anything that fails shows no name at all.
enum FollowDrawing {
    static func view(_ attributes: SessionActivityAttributes, _ state: SessionActivityAttributes.ContentState) -> FollowView? {
        let pairings = PushPairingRecord.all(store: Shared.keychain).map { (id: $0.id, key: $0.keys.aeadKey) }
        guard case .success(let v) = ActivityMemory().draw(attributes: attributes.c, state: state.c, pairings: pairings)
        else { return nil }
        return v
    }

    static func link(_ v: FollowView?) -> URL {
        guard let v, let title = v.title, LockScreenStore().policy.showsNames else {
            return URL(string: "mindflock://needs-you")!
        }
        var c = URLComponents()
        c.scheme = "mindflock"
        c.host = "session"
        c.path = "/" + title
        c.queryItems = [URLQueryItem(name: "computer", value: v.pairing)]
        return c.url ?? URL(string: "mindflock://needs-you")!
    }
}

struct FollowActivityWidget: Widget {
    var body: some WidgetConfiguration {
        ActivityConfiguration(for: SessionActivityAttributes.self) { context in
            let v = FollowDrawing.view(context.attributes, context.state)
            FollowLockView(view: v, policy: LockScreenStore().policy)
                .activityBackgroundTint(Color("Background"))
                .widgetURL(FollowDrawing.link(v))
        } dynamicIsland: { context in
            let v = FollowDrawing.view(context.attributes, context.state)
            let policy = LockScreenStore().policy
            return DynamicIsland {
                DynamicIslandExpandedRegion(.leading) { FollowStateIcon(view: v).font(.title3) }
                DynamicIslandExpandedRegion(.trailing) { FollowCompactTrailing(view: v) }
                DynamicIslandExpandedRegion(.bottom) {
                    FollowLockView(view: v, policy: policy)
                }
            } compactLeading: {
                FollowStateIcon(view: v)
            } compactTrailing: {
                FollowCompactTrailing(view: v)
            } minimal: {
                FollowStateIcon(view: v)
            }
            .widgetURL(FollowDrawing.link(v))
        }
    }
}
