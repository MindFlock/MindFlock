import SwiftUI
import UIKit

/// The lock and the app switcher cover: the logo on the background, and when
/// locked, Unlock. Nothing else: no computer name, no session, no count.
struct LockScreen: View {
    @ObservedObject var lock: LockController

    var body: some View {
        VStack(spacing: Brand.s5) {
            Spacer()
            Brand.logo.resizable().scaledToFit().frame(width: 72, height: 72)
                .foregroundStyle(Brand.text)
                .accessibilityHidden(true)
            if lock.locked {
                Text("MindFlock is locked")
                    .font(.title3.weight(.semibold))
                    .foregroundStyle(Brand.text)
            }
            Spacer()
            if lock.locked && !lock.asking {
                Button("Unlock with \(lock.methodName)") { Task { await lock.unlock() } }
                    .buttonStyle(PrimaryButton())
                    .padding(.horizontal, Brand.s5)
                    .padding(.bottom, Brand.s5)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Brand.background.ignoresSafeArea())
        .accessibilityElement(children: .contain)
        .accessibilityLabel(lock.locked ? "MindFlock is locked" : "MindFlock")
    }
}

/// A window above everything the app shows (sheets, alerts, the scanner),
/// holding `LockScreen` while the app is locked or covered. A view inside the
/// main window can't cover a sheet; a window at alert level + 1 can.
@MainActor final class LockWindow {
    private var window: UIWindow?

    func attach(_ lock: LockController) {
        lock.onChange = { [weak self, weak lock] in
            guard let self, let lock else { return }
            self.update(lock)
        }
        update(lock)
    }

    func update(_ lock: LockController) {
        let show = lock.locked || lock.covered
        if lock.locked || (lock.covered && lock.wentToBackground) {
            // The keyboard draws above every window, suggestions included:
            // locked, or on the way to the app switcher, nothing keeps it up.
            // (A pull of Control Center only covers: typing carries on after.)
            for s in UIApplication.shared.connectedScenes.compactMap({ $0 as? UIWindowScene }) {
                for w in s.windows where w !== window { w.endEditing(true) }
            }
        }
        if show, window == nil, let scene = Self.scene() {
            let w = UIWindow(windowScene: scene)
            w.windowLevel = .alert + 1
            let host = UIHostingController(rootView: LockScreen(lock: lock))
            host.view.backgroundColor = UIColor(named: "Background")
            w.rootViewController = host
            w.isHidden = false
            window = w
        } else if !show, let w = window {
            w.isHidden = true
            window = nil
        }
    }

    private static func scene() -> UIWindowScene? {
        let scenes = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }
        return scenes.first { $0.activationState == .foregroundActive }
            ?? scenes.first { $0.activationState == .foregroundInactive } ?? scenes.first
    }
}

/// Settings › Face ID: when the app asks, and what it covers.
struct LockSettingsView: View {
    @ObservedObject var lock: LockController

    var body: some View {
        List {
            Section {
                Picker("Require \(lock.methodName)", selection: Binding(
                    get: { lock.timing }, set: { lock.timing = $0 })) {
                    ForEach(LockTiming.allCases) { t in Text(t.words).tag(t) }
                }
                .pickerStyle(.inline)
                .labelsHidden()
                .listRowBackground(Brand.panel)
            } header: {
                Text("Require \(lock.methodName)")
            } footer: {
                Text(footer).foregroundStyle(Brand.muted)
            }
        }
        .scrollContentBackground(.hidden)
        .background(Brand.background.ignoresSafeArea())
        .navigationTitle(lock.methodName)
        .navigationBarTitleDisplayMode(.inline)
    }

    private var footer: String {
        if lock.availability == .none {
            return "This iPhone has no passcode, so MindFlock can't lock. Set a passcode in the iPhone's Settings to use it."
        }
        switch lock.timing {
        case .never:
            return "MindFlock opens without asking, and the app switcher shows its screen."
        default:
            return "While it is on, the app switcher shows only the MindFlock logo."
        }
    }
}
