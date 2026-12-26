import SwiftUI

/// The demo flock on screen: the phone home (the loop, Needs you, Working,
/// Quiet, the Dispatch bar), the stack of cards with No and Yes, and a
/// session page. Drawn natively from bundled data (`DemoFlock`), never in the
/// web view, so the web view's origin rules are untouched: it still loads
/// only paired computers, and the demo loads nothing at all.
///
/// Marked on every screen: a band at the top says "Demo flock · nothing here
/// is real" with *Leave the demo*, the computer is called "Demo computer",
/// and every answer says it went nowhere.
struct DemoView: View {
    @EnvironmentObject private var model: AppModel
    @StateObject private var flock = DemoFlock()
    @State private var stackOpen = false
    @State private var openSession: DemoFlock.Session?
    @State private var draft = ""

    var body: some View {
        VStack(spacing: 0) {
            DemoBand { model.leaveDemo() }
            ScrollView {
                VStack(alignment: .leading, spacing: Brand.s4) {
                    head
                    FlockList(snapshot: flock.snapshot,
                              goThrough: { stackOpen = true },
                              openRow: { r in openSession = flock.session(r.title) })
                }
                .padding(.horizontal, Brand.s4)
                .padding(.vertical, Brand.s3)
            }
            .scrollDismissesKeyboard(.immediately)
            // The bar: the effect line and Dispatch on one opaque panel with a
            // hairline above, so the list ends above it and no row sits under
            // the line.
            VStack(spacing: 0) {
                if let line = flock.effect {
                    Text(line).font(.footnote).foregroundStyle(Brand.muted)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(.horizontal, Brand.s4)
                        .padding(.top, Brand.s2)
                }
                dispatchBar
            }
            .background(Brand.background)
            .overlay(alignment: .top) { Rectangle().fill(Brand.border).frame(height: 1) }
        }
        .background(Brand.background.ignoresSafeArea())
        .sheet(isPresented: $stackOpen) { DemoStack(flock: flock) }
        .sheet(item: $openSession) { s in DemoSession(flock: flock, title: s.title) }
        .onAppear {
            // A debug build in the simulator: `-MFOpenDemo stack` opens the stack.
            #if DEBUG && targetEnvironment(simulator)
            if UserDefaults.standard.string(forKey: "MFOpenDemo") == "stack" { stackOpen = true }
            #endif
        }
    }

    private var head: some View {
        VStack(alignment: .leading, spacing: Brand.s2) {
            HStack(spacing: Brand.s2) {
                Brand.logo.resizable().scaledToFit().frame(width: 22, height: 22)
                    .foregroundStyle(Brand.text)
                    .accessibilityHidden(true)
                Text("MindFlock").font(.headline).foregroundStyle(Brand.text)
                Spacer()
                Text(DemoFlock.computerName).font(.footnote).foregroundStyle(Brand.muted)
                    .padding(.horizontal, Brand.s2).padding(.vertical, 2)
                    .overlay(Capsule().stroke(Brand.border))
            }
            HStack(spacing: Brand.s1) {
                pill("2 incoming")
                Image(systemName: "chevron.right").font(.caption2).foregroundStyle(Brand.muted)
                pill("2 on routes")
                Image(systemName: "chevron.right").font(.caption2).foregroundStyle(Brand.muted)
                pill("\(flock.cards.count) need you", hot: !flock.cards.isEmpty)
            }
            Text("\(flock.working) working").font(.footnote).foregroundStyle(Brand.muted)
        }
    }

    private func pill(_ words: String, hot: Bool = false) -> some View {
        Text(words).font(.footnote.weight(.semibold))
            .foregroundStyle(hot ? Brand.attn : Brand.text)
            .padding(.horizontal, Brand.s2).padding(.vertical, Brand.s1)
            .background(Brand.panel, in: Capsule())
            .overlay(Capsule().stroke(Brand.border))
    }

    private var dispatchBar: some View {
        HStack(spacing: Brand.s2) {
            TextField("Tell your agents anything…", text: $draft)
                .submitLabel(.send)
                .onSubmit { flock.dispatch(draft); draft = "" }
                .padding(.horizontal, Brand.s3)
                .frame(minHeight: 44)
                .background(Brand.panel, in: RoundedRectangle(cornerRadius: Brand.radius))
                .overlay(RoundedRectangle(cornerRadius: Brand.radius).stroke(Brand.border))
                .foregroundStyle(Brand.text)
            Button {
                flock.dispatch(draft); draft = ""
            } label: {
                Image(systemName: "arrow.up").font(.body.weight(.semibold)).frame(width: 44, height: 44)
            }
            .foregroundStyle(Brand.text)
            .background(Brand.panel, in: RoundedRectangle(cornerRadius: Brand.radius))
            .overlay(RoundedRectangle(cornerRadius: Brand.radius).stroke(Brand.border))
            .disabled(draft.trimmingCharacters(in: .whitespaces).isEmpty)
            .accessibilityLabel("Send")
        }
        .padding(.horizontal, Brand.s4)
        .padding(.vertical, Brand.s2)
    }
}

/// The band on every demo screen.
struct DemoBand: View {
    var leave: (() -> Void)?

    var body: some View {
        // One line at the default text size on a 6.3-inch phone (about 380 of
        // 402 pt): regular weight for the sentence, a narrow pill, tight gaps.
        HStack(spacing: Brand.s1) {
            Text("DEMO").font(.caption.weight(.bold)).foregroundStyle(Brand.accentInk)
                .padding(.horizontal, 6).padding(.vertical, 2)
                .background(Brand.accent, in: Capsule())
            Text("Demo flock · nothing here is real").font(.footnote)
                .foregroundStyle(Brand.text)
                .lineLimit(1)
            Spacer(minLength: Brand.s1)
            if let leave {
                Button("Leave the demo", action: leave).font(.footnote).foregroundStyle(Brand.text)
            }
        }
        .padding(.horizontal, Brand.s4)
        .padding(.vertical, Brand.s2)
        .background(Brand.panel)
        .overlay(alignment: .bottom) { Rectangle().fill(Brand.border).frame(height: 1) }
        .accessibilityElement(children: .combine)
    }
}

/// The stack: one card at a time, No on the left and Yes on the right
/// (thumb-sized), the fold open below. A No asks for a note first.
struct DemoStack: View {
    @ObservedObject var flock: DemoFlock
    @Environment(\.dismiss) private var dismiss
    @State private var noFor: DemoFlock.Card?
    @State private var note = ""

    var body: some View {
        VStack(spacing: 0) {
            DemoBand()
            if let card = flock.cards.first {
                ScrollView {
                    VStack(alignment: .leading, spacing: Brand.s3) {
                        HStack(spacing: Brand.s2) {
                            StatusIcon(group: .needs)
                            Text(card.session).font(.headline).foregroundStyle(Brand.text)
                            Spacer()
                            Text("1 of \(flock.cards.count)").font(.footnote).foregroundStyle(Brand.muted)
                        }
                        Text(card.headline).font(.title3.weight(.semibold)).foregroundStyle(Brand.text)
                            .fixedSize(horizontal: false, vertical: true)
                        Text(card.detail).font(.system(.subheadline, design: .monospaced))
                            .foregroundStyle(Brand.text)
                            .padding(Brand.s3)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .background(Brand.panel, in: RoundedRectangle(cornerRadius: Brand.radius))
                            .overlay(RoundedRectangle(cornerRadius: Brand.radius).stroke(Brand.border))
                        Text("Yes will \(card.yes). In the demo, nothing is sent.")
                            .font(.footnote).foregroundStyle(Brand.muted)
                    }
                    .padding(Brand.s4)
                }
                HStack(spacing: Brand.s3) {
                    Button("No…") { noFor = card; note = "" }.buttonStyle(QuietButton())
                    Button("Yes") { flock.yes(card) }.buttonStyle(PrimaryButton())
                }
                .padding(Brand.s4)
            } else {
                Spacer()
                Text("Nothing needs you.").font(.title3.weight(.semibold)).foregroundStyle(Brand.text)
                Text("\(flock.working) working").font(.subheadline).foregroundStyle(Brand.muted)
                Spacer()
                Button("Back to the home") { dismiss() }.buttonStyle(QuietButton()).padding(Brand.s4)
            }
        }
        .background(Brand.background.ignoresSafeArea())
        .sheet(item: $noFor) { card in
            VStack(alignment: .leading, spacing: Brand.s3) {
                Text("What should \(card.session) do instead?").font(.headline).foregroundStyle(Brand.text)
                TextField("Tell it why…", text: $note, axis: .vertical)
                    .lineLimit(2...5)
                    .padding(Brand.s3)
                    .background(Brand.panel, in: RoundedRectangle(cornerRadius: Brand.radius))
                    .overlay(RoundedRectangle(cornerRadius: Brand.radius).stroke(Brand.border))
                let empty = note.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                Button("Send") { flock.no(card, note: note); noFor = nil }
                    .buttonStyle(PrimaryButton())
                    .disabled(empty).opacity(empty ? 0.5 : 1)
                Text("In the demo, your note goes nowhere.").font(.footnote).foregroundStyle(Brand.muted)
                Spacer()
            }
            .padding(Brand.s5)
            .background(Brand.background.ignoresSafeArea())
            .presentationDetents([.medium])
        }
    }
}

/// A session page: head, the route line, what the agent did (as a terminal
/// would show it), and "Tell it something…".
struct DemoSession: View {
    @ObservedObject var flock: DemoFlock
    let title: String
    @Environment(\.dismiss) private var dismiss
    @State private var draft = ""

    var body: some View {
        VStack(spacing: 0) {
            DemoBand()
            if let s = flock.session(title) {
                VStack(alignment: .leading, spacing: Brand.s3) {
                    HStack(spacing: Brand.s2) {
                        StatusIcon(group: flock.snapshot.rows.first { $0.title == title }
                            .map { $0.needsYou ? .needs : $0.group } ?? s.group)
                        Text(s.title).font(.headline).foregroundStyle(Brand.text)
                        Spacer()
                        Button("Done") { dismiss() }.foregroundStyle(Brand.text)
                    }
                    if !s.route.isEmpty {
                        Text(s.route).font(.footnote).foregroundStyle(Brand.muted)
                    }
                    ScrollView {
                        VStack(alignment: .leading, spacing: Brand.s1) {
                            ForEach(Array(s.transcript.enumerated()), id: \.offset) { _, line in
                                Text(line).font(.system(.footnote, design: .monospaced)).foregroundStyle(Brand.text)
                                    .frame(maxWidth: .infinity, alignment: .leading)
                            }
                        }
                        .padding(Brand.s3)
                    }
                    .background(Brand.panel, in: RoundedRectangle(cornerRadius: Brand.radius))
                    .overlay(RoundedRectangle(cornerRadius: Brand.radius).stroke(Brand.border))
                    TextField("Tell it something…", text: $draft)
                        .submitLabel(.send)
                        .onSubmit { flock.tell(title, draft); draft = "" }
                        .padding(.horizontal, Brand.s3)
                        .frame(minHeight: 44)
                        .background(Brand.panel, in: RoundedRectangle(cornerRadius: Brand.radius))
                        .overlay(RoundedRectangle(cornerRadius: Brand.radius).stroke(Brand.border))
                }
                .padding(Brand.s4)
            }
        }
        .background(Brand.background.ignoresSafeArea())
    }
}
