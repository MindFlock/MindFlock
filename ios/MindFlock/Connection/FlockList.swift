import SwiftUI

/// The home's blocks drawn natively from a `FlockSnapshot`: the Needs you
/// block, then Working and Quiet rows (SPEC §11 "Home"). Used read-only by
/// the last-seen view and, with a tap per row, by the demo flock. Native on
/// purpose: neither ever loads a page, so the web view's origin rules stay
/// exactly as they are (it shows only paired computers).
struct FlockList: View {
    let snapshot: FlockSnapshot
    /// Rows dimmed, nothing to press (the last-seen view).
    var readOnly = false
    /// "Go through them" (the demo's stack); nil hides the button.
    var goThrough: (() -> Void)?
    /// A row's tap (the demo's session page); nil: rows don't respond.
    var openRow: ((FlockSnapshot.Row) -> Void)?

    var body: some View {
        VStack(alignment: .leading, spacing: Brand.s4) {
            needsBlock
            group("Working", snapshot.working)
            group("Quiet", snapshot.quiet)
        }
    }

    private var needsBlock: some View {
        VStack(alignment: .leading, spacing: Brand.s2) {
            let n = snapshot.needYou ?? snapshot.needs.count
            Text(n == 0 ? "Nothing needs you." : "\(n) need\(n == 1 ? "s" : "") you")
                .font(.title3.weight(.semibold))
                .foregroundStyle(n == 0 ? Brand.text : Brand.attn)
            if !snapshot.parts.isEmpty {
                Text(snapshot.parts).font(.subheadline).foregroundStyle(Brand.muted)
            }
            if !snapshot.first.isEmpty, n > 0 {
                Text("First: \(snapshot.first)").font(.subheadline).foregroundStyle(Brand.text)
                    .lineLimit(2)
            }
            if let goThrough, n > 0 {
                Button("Go through them", action: goThrough).buttonStyle(PrimaryButton())
                    .padding(.top, Brand.s1)
            }
        }
        .padding(Brand.s4)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Brand.panel, in: RoundedRectangle(cornerRadius: Brand.radius))
        .overlay(RoundedRectangle(cornerRadius: Brand.radius).stroke(Brand.border))
        .opacity(readOnly ? 0.6 : 1)
    }

    @ViewBuilder private func group(_ title: String, _ rows: [FlockSnapshot.Row]) -> some View {
        if !rows.isEmpty {
            VStack(alignment: .leading, spacing: 0) {
                Text(title).font(.footnote.weight(.semibold)).foregroundStyle(Brand.muted)
                    .padding(.bottom, Brand.s2)
                ForEach(rows) { r in
                    if let openRow, !readOnly {
                        Button { openRow(r) } label: { FlockRow(row: r) }.buttonStyle(.plain)
                    } else {
                        FlockRow(row: r).opacity(readOnly ? 0.55 : 1)
                    }
                    Divider().overlay(Brand.border)
                }
            }
        }
    }
}

/// One row: the status icon (the only colour), the title, the task line.
struct FlockRow: View {
    let row: FlockSnapshot.Row

    var body: some View {
        HStack(alignment: .top, spacing: Brand.s3) {
            StatusIcon(group: row.needsYou ? .needs : row.group).padding(.top, 2)
            VStack(alignment: .leading, spacing: 2) {
                Text(row.title).font(.body).foregroundStyle(Brand.text).lineLimit(1)
                if !row.line.isEmpty {
                    Text(row.line).font(.footnote).foregroundStyle(Brand.muted).lineLimit(1)
                }
            }
            Spacer(minLength: 0)
        }
        .padding(.vertical, Brand.s3)
        .contentShape(Rectangle())
    }
}

/// The 18 pt status icon; its word is its label (SPEC §11: no state words on rows).
struct StatusIcon: View {
    let group: FlockSnapshot.Group
    /// 18 pt at the default text size; grows with Dynamic Type.
    @ScaledMetric(relativeTo: .subheadline) private var side: CGFloat = 18

    var body: some View {
        Image(systemName: symbol)
            .font(.subheadline.weight(.semibold))
            .frame(width: side, height: side)
            .foregroundStyle(group == .needs ? Brand.attn : group == .working ? Brand.text : Brand.muted)
            .accessibilityLabel(label)
    }

    private var symbol: String {
        switch group {
        case .needs: return "exclamationmark.circle.fill"
        case .working: return "circle.dotted.circle"
        case .quiet: return "moon"
        }
    }

    private var label: String {
        switch group {
        case .needs: return "Needs you"
        case .working: return "Working"
        case .quiet: return "Quiet"
        }
    }
}

/// "Look at how things were at 2:14 pm": the home as last seen, read-only,
/// every row dimmed, no Yes or No anywhere, and the time it is from at the top.
struct LastSeenView: View {
    let snapshot: FlockSnapshot
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: Brand.s4) {
                    Label {
                        Text("How things were at \(LastReached.words(snapshot.takenAt)). Read-only: nothing here can be answered or changed.")
                    } icon: {
                        Image(systemName: "clock").foregroundStyle(Brand.muted)
                    }
                    .font(.subheadline)
                    .foregroundStyle(Brand.muted)
                    .fixedSize(horizontal: false, vertical: true)
                    FlockList(snapshot: snapshot, readOnly: true)
                }
                .padding(Brand.s5)
            }
            .background(Brand.background.ignoresSafeArea())
            .navigationTitle("\(snapshot.computerName) · last seen")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") { dismiss() }.foregroundStyle(Brand.text)
                }
            }
        }
    }
}
