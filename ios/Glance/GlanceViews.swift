import SwiftUI

/// The 1.0 tokens as the widgets and the Live Activity use them. The
/// colours are the asset catalog's (the app's, and the widget extension's
/// copy of the same colour sets); colour only marks state (SPEC §4.3).
enum GlanceStyle {
    static let text = Color("Text")
    static let muted = Color("Muted")
    static let accent = Color("AccentColor")
    static let attn = Color("Attn")
    static let danger = Color("Danger")
    static let s1: CGFloat = 4
    static let s2: CGFloat = 8
    static let s3: CGFloat = 12
}

/// The words the widgets say, in one place (tested).
enum GlanceWords {
    static let needYou = "Need you"
    static let unknown = "–"
    static let nothingWaits = "Nothing waits for you"
    static let openToSee = "Open MindFlock to see them"
    static let notSetUp = "Open MindFlock and connect a computer"

    static func count(_ n: Int?) -> String { n.map(String.init) ?? unknown }

    /// "As of 2:14 pm", "As of yesterday 9:02 pm", "As of 24 Dec". Every
    /// number says when it is from: none is ever shown as now.
    static func asOf(_ at: Date, now: Date, calendar: Calendar = .current) -> String {
        let time = at.formatted(date: .omitted, time: .shortened)
        if calendar.isDate(at, inSameDayAs: now) { return "As of \(time)" }
        if let y = calendar.date(byAdding: .day, value: -1, to: now), calendar.isDate(at, inSameDayAs: y) {
            return "As of yesterday \(time)"
        }
        return "As of " + at.formatted(.dateTime.day().month(.abbreviated))
    }

    /// The Lock Screen's inline line: "3 need you · 2:14 pm".
    static func inline(_ s: FlockSummary?, now: Date) -> String {
        guard let s else { return "MindFlock" }
        let n = s.count.map { $0 == 1 ? "1 needs you" : "\($0) need you" } ?? "Need you: \(unknown)"
        return "\(n) · " + asOf(s.at, now: now).replacingOccurrences(of: "As of ", with: "")
    }

    /// The top card's line, or what stands in for it.
    static func topLine(_ s: FlockSummary, policy: LockScreenPolicy) -> String {
        guard let count = s.count else { return openToSee }
        if count == 0 { return nothingWaits }
        guard policy.choice == .sessionAndHeadline, let top = s.top, !top.headline.isEmpty else {
            return count == 1 ? LockScreenPolicy.hiddenLine : openToSee
        }
        return top.headline
    }
}

/// Home Screen, small: the Needs you count and the top card's headline.
/// "As of …": muted while fresh; once the numbers are older than
/// `FlockSummary.freshFor`, a clock and full contrast, so an old number is
/// never read as now.
struct AsOfLine: View {
    let summary: FlockSummary
    let now: Date
    var lines = 1

    var body: some View {
        let fresh = summary.isFresh(now: now)
        HStack(spacing: 2) {
            if !fresh { Image(systemName: "clock").accessibilityHidden(true) }
            Text(GlanceWords.asOf(summary.at, now: now))
        }
        .font(fresh ? .caption2 : .caption2.weight(.semibold))
        .foregroundStyle(fresh ? GlanceStyle.muted : GlanceStyle.text)
        .lineLimit(lines)
        .minimumScaleFactor(0.7)
        .fixedSize(horizontal: false, vertical: true)
        // When something must give, it is never the time.
        .layoutPriority(1)
    }
}

struct NeedsYouSmallView: View {
    let summary: FlockSummary?
    let policy: LockScreenPolicy
    let now: Date
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        VStack(alignment: .leading, spacing: GlanceStyle.s1) {
            Text(GlanceWords.needYou)
                .font(.caption.weight(.semibold))
                .foregroundStyle(GlanceStyle.muted)
            if let s = summary {
                Text(GlanceWords.count(s.count))
                    .font(.largeTitle.weight(.semibold).monospacedDigit())
                    .foregroundStyle(s.isFresh(now: now) ? GlanceStyle.text : GlanceStyle.muted)
                    .minimumScaleFactor(0.5)
                    .accessibilityLabel(s.count.map { "\($0) need you" } ?? "Not known how many need you")
                    .accessibilityValue(GlanceWords.asOf(s.at, now: now))
                Text(GlanceWords.topLine(s, policy: policy))
                    .font(.footnote)
                    .foregroundStyle(GlanceStyle.text)
                    .lineLimit(typeSize >= .xxLarge ? 1 : 2)
                    .privacySensitive(policy.namesOnlyUnlocked)
                Spacer(minLength: 0)
                AsOfLine(summary: s, now: now, lines: 2)
            } else {
                Text(GlanceWords.unknown).font(.largeTitle.weight(.semibold))
                Text(GlanceWords.notSetUp).font(.footnote).foregroundStyle(GlanceStyle.muted)
                Spacer(minLength: 0)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    }
}

/// Home Screen, medium: incoming › on routes › need you, the usage line, and
/// the other computers that are not on.
struct FlockMediumView: View {
    let summary: FlockSummary?
    let policy: LockScreenPolicy
    let now: Date

    var body: some View {
        VStack(alignment: .leading, spacing: GlanceStyle.s2) {
            if let s = summary {
                HStack(alignment: .firstTextBaseline, spacing: GlanceStyle.s3) {
                    number(s.incoming, "Incoming", fresh: s.isFresh(now: now))
                    chevron
                    number(s.onRoutes, "On routes", fresh: s.isFresh(now: now))
                    chevron
                    number(s.needYou ?? s.count, "Need you", fresh: s.isFresh(now: now), hot: (s.count ?? 0) > 0)
                }
                Text(GlanceWords.topLine(s, policy: policy))
                    .font(.footnote)
                    .lineLimit(1)
                    .privacySensitive(policy.namesOnlyUnlocked)
                Spacer(minLength: 0)
                HStack(spacing: GlanceStyle.s2) {
                    if let usage = s.usage { Text(usage).lineLimit(1) }
                    ForEach(s.computers.filter { $0.state != "on" }.prefix(2), id: \.name) { c in
                        Text("\(c.name) \(Self.word(c.state))").lineLimit(1)
                    }
                    Spacer(minLength: 0)
                    AsOfLine(summary: s, now: now)
                }
                .font(.caption2)
                .foregroundStyle(GlanceStyle.muted)
            } else {
                Text(GlanceWords.notSetUp).font(.footnote).foregroundStyle(GlanceStyle.muted)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    }

    static func word(_ state: String?) -> String {
        switch state {
        case "off": return "is off"
        case "no_access": return "can't be reached from here"
        case "on": return "is on"
        default: return GlanceWords.unknown
        }
    }

    private var chevron: some View {
        Image(systemName: "chevron.right").font(.caption2).foregroundStyle(GlanceStyle.muted)
            .accessibilityHidden(true)
    }

    private func number(_ n: Int?, _ label: String, fresh: Bool, hot: Bool = false) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: GlanceStyle.s1) {
                if hot {
                    Image(systemName: "exclamationmark.circle.fill").foregroundStyle(GlanceStyle.attn)
                        .font(.caption).accessibilityHidden(true)
                }
                Text(GlanceWords.count(n))
                    .font(.title2.weight(.semibold).monospacedDigit())
                    .foregroundStyle(fresh ? GlanceStyle.text : GlanceStyle.muted)
            }
            Text(label).font(.caption2).foregroundStyle(GlanceStyle.muted)
        }
        .accessibilityElement(children: .combine)
        .accessibilityLabel("\(label): \(n.map(String.init) ?? "not known")")
    }
}

/// Lock Screen, circular: the count and when it is from. Numbers only.
struct NeedsYouCircularView: View {
    let summary: FlockSummary?
    let now: Date

    var body: some View {
        VStack(spacing: 0) {
            Text(GlanceWords.count(summary?.count))
                .font(.title2.weight(.semibold).monospacedDigit())
                .minimumScaleFactor(0.5)
                .opacity(summary?.isFresh(now: now) == true ? 1 : 0.55)
            Text(summary.map { $0.at.formatted(date: .omitted, time: .shortened) } ?? "")
                .font(.system(.caption2, design: .rounded))
                .minimumScaleFactor(0.5)
                .lineLimit(1)
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(GlanceWords.inline(summary, now: now))
    }
}

/// The state icon of a followed session (colour only here and in the dots).
struct FollowStateIcon: View {
    let view: FollowView?

    var body: some View {
        let (name, color, label): (String, Color, String) = {
            guard let v = view else { return ("circle", GlanceStyle.muted, "Not known") }
            if v.failed { return ("xmark.octagon.fill", GlanceStyle.danger, "Failed") }
            if v.needsYou { return ("exclamationmark.circle.fill", GlanceStyle.attn, "Needs you") }
            if v.ended || v.state == "done" { return ("checkmark.circle.fill", GlanceStyle.accent, "Done") }
            return ("circle.dotted.circle", GlanceStyle.accent, "Working")
        }()
        Image(systemName: name).foregroundStyle(color).accessibilityLabel(label)
    }
}

/// The route's dots: one per step.
struct RouteDots: View {
    let dots: [String]

    var body: some View {
        HStack(spacing: GlanceStyle.s1) {
            ForEach(Array(dots.enumerated()), id: \.offset) { _, d in
                Circle()
                    .fill(Self.color(d))
                    .overlay(Circle().stroke(GlanceStyle.muted, lineWidth: d == "todo" ? 1 : 0))
                    .frame(width: d == "now" || d == "you" ? 10 : 7, height: d == "now" || d == "you" ? 10 : 7)
            }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(Self.label(dots))
    }

    static func color(_ d: String) -> Color {
        switch d {
        case "done", "now": return GlanceStyle.accent
        case "you": return GlanceStyle.attn
        case "failed": return GlanceStyle.danger
        default: return .clear
        }
    }

    static func label(_ dots: [String]) -> String {
        let done = dots.filter { $0 == "done" }.count
        return "\(done) of \(dots.count) steps done"
    }
}

/// The Live Activity on the Lock Screen. Names, steps and the question show
/// only as far as the person allowed (`LockScreenPolicy`).
struct FollowLockView: View {
    /// nil: the note could not be opened or failed a check.
    let view: FollowView?
    let policy: LockScreenPolicy

    var body: some View {
        HStack(alignment: .top, spacing: GlanceStyle.s3) {
            FollowStateIcon(view: view).font(.title3)
            VStack(alignment: .leading, spacing: GlanceStyle.s1) {
                Text(title)
                    .font(.headline)
                    .lineLimit(1)
                    .privacySensitive(policy.showsNames && policy.namesOnlyUnlocked)
                if let line = stepLine {
                    Text(line).font(.subheadline).foregroundStyle(GlanceStyle.muted).lineLimit(1)
                        .privacySensitive(policy.showsNames && policy.namesOnlyUnlocked)
                }
                if let v = view, !v.dots.isEmpty { RouteDots(dots: v.dots) }
                if let q = question {
                    Text(q).font(.subheadline).lineLimit(2)
                        .privacySensitive(policy.namesOnlyUnlocked)
                }
            }
            Spacer(minLength: 0)
        }
        .padding(GlanceStyle.s3)
    }

    var title: String {
        guard let v = view else { return "MindFlock" }
        return policy.showsNames ? (v.title ?? LockScreenPolicy.hiddenFollow) : LockScreenPolicy.hiddenFollow
    }

    var stepLine: String? {
        guard let v = view else { return LockScreenPolicy.hiddenFollow }
        let parts = [v.stepLine, policy.showsNames ? v.step : nil].compactMap { $0 }
        if v.ended, parts.isEmpty { return "Finished" }
        return parts.isEmpty ? nil : parts.joined(separator: " · ")
    }

    var question: String? {
        guard let v = view, v.needsYou, !v.ended else { return nil }
        guard policy.showsNames, let h = v.headline else { return LockScreenPolicy.hiddenLine }
        return h
    }
}

/// The Dynamic Island's compact and minimal parts.
struct FollowCompactTrailing: View {
    let view: FollowView?
    var body: some View {
        if let v = view, let n = v.stepNumber, let of = v.stepCount {
            Text("\(n)/\(of)").font(.caption.monospacedDigit())
                .accessibilityLabel("Step \(n) of \(of)")
        } else {
            FollowStateIcon(view: view)
        }
    }
}
