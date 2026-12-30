import SwiftUI

/// The web view, always there underneath, and the native screen over it
/// when one is needed. The app adds no tab bar: navigation is the page's own.
struct RootView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        ZStack {
            Brand.background.ignoresSafeArea()
            WebShellView(shell: model.shell)
                // Edge to edge (the page pads itself with env(safe-area-inset-*)),
                // but not under the keyboard: the keyboard shrinks the page, as
                // /m asks with interactive-widget=resizes-content, so Home's field
                // and a session's box stay above it (w156).
                .ignoresSafeArea(.container)
                .opacity(model.screen == .web && !model.pageLoading ? 1 : 0)
                .accessibilityHidden(model.screen != .web)
            overlay
        }
        .overlay(alignment: .top) {
            if model.screen == .web { HeldBanner(reach: model.reach).padding(.top, Brand.s6) }
        }
        .sheet(isPresented: $model.showingComputers) {
            ComputersView().environmentObject(model)
        }
        .sheet(isPresented: $model.showingPaste) {
            PasteLinkView().environmentObject(model)
        }
        .sheet(item: $model.linkToConfirm) { item in
            ConfirmLinkView(link: item.link).environmentObject(model)
        }
        .fullScreenCover(isPresented: $model.scanning, onDismiss: {
            if model.scanning == false { model.finishScan(nil) }
        }) {
            ScanSheet().environmentObject(model)
        }
    }

    @ViewBuilder private var overlay: some View {
        switch model.screen {
        case .pair(let adding):
            PairScreen(adding: adding)
        case .pairing(let host):
            WaitingView(line: "Connecting to \(host)…")
        case .connected(let name, let note):
            MessageView(message: Message(
                title: "Connected to \(name)", body: note,
                buttons: [.init(label: "Open MindFlock", primary: true) {
                    if let c = model.current { Task { await model.open(c) } }
                }]))
        case .notifications(let name):
            NotificationsScreen(name: name)
        case .message(let m):
            MessageView(message: m)
        case .web:
            if model.pageLoading { WaitingView(line: nil) }
        case .unreachable(let id):
            if let c = model.computers.first(where: { $0.id == id }) {
                CantReachView(reach: model.reach, computer: c)
            } else {
                PairScreen(adding: false)
            }
        case .demo:
            DemoView()
        }
    }
}

/// The logo and, when there is one, a line saying what the app is doing.
struct WaitingView: View {
    let line: String?

    var body: some View {
        VStack(spacing: Brand.s4) {
            Brand.logo.resizable().scaledToFit().frame(width: 72, height: 72)
                .foregroundStyle(Brand.text)
                .accessibilityHidden(true)
            if let line {
                Text(line).font(.body).foregroundStyle(Brand.muted)
            }
            ProgressView().tint(Brand.muted)
                .accessibilityIdentifier("mf.waiting")  // LiveServerUITests
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Brand.background.ignoresSafeArea())
    }
}

/// A native screen: logo, title, a line or two, then its buttons (the first
/// primary one filled with the accent, the rest outlined).
struct MessageView: View {
    let message: Message

    var body: some View {
        VStack(alignment: .leading, spacing: Brand.s4) {
            Spacer()
            Brand.logo.resizable().scaledToFit().frame(width: 44, height: 44)
                .foregroundStyle(Brand.text)
                .accessibilityHidden(true)
            Text(message.title)
                .font(.title2.weight(.semibold))
                .foregroundStyle(Brand.text)
                .fixedSize(horizontal: false, vertical: true)
            Text(message.body)
                .font(.body)
                .foregroundStyle(Brand.muted)
                .fixedSize(horizontal: false, vertical: true)
            Spacer()
            VStack(spacing: Brand.s3) {
                ForEach(message.buttons) { b in
                    if b.primary {
                        Button(b.label) { b.action() }.buttonStyle(PrimaryButton())
                    } else {
                        Button(b.label) { b.action() }.buttonStyle(QuietButton())
                    }
                }
            }
        }
        .padding(.horizontal, Brand.s5)
        .padding(.bottom, Brand.s5)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
        .background(Brand.background.ignoresSafeArea())
    }
}
