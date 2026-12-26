import SwiftUI
import UIKit

@main
struct MindFlockApp: App {
    @UIApplicationDelegateAdaptor(AppDelegate.self) private var appDelegate
    @StateObject private var model = AppModel()
    @Environment(\.scenePhase) private var phase
    @State private var lockWindow = LockWindow()

    var body: some Scene {
        WindowGroup {
            RootView()
                .environmentObject(model)
                .onAppear {
                    // The cover first, so nothing shows before it can.
                    lockWindow.attach(model.lock)
                    model.lock.observeScenes()
                    model.start()
                    if let type = QuickActions.take() { model.quickAction(type) }
                }
                .onOpenURL { model.handle(url: $0) }
                .onChange(of: phase) { _, now in
                    model.sceneActive = now == .active
                    if now == .active { Task { await model.tick() } }
                }
                .onReceive(NotificationCenter.default.publisher(for: QuickActions.notification)) { note in
                    if let type = note.object as? String { model.quickAction(type) }
                }
        }
    }
}

/// Home Screen quick actions (Info.plist `UIApplicationShortcutItems`).
enum QuickActions {
    static let notification = Notification.Name("MindFlockQuickAction")
    private static var pending: String?

    static func hold(_ type: String) { pending = type }
    static func take() -> String? { defer { pending = nil }; return pending }
}

final class AppDelegate: NSObject, UIApplicationDelegate {
    func application(_ application: UIApplication, configurationForConnecting session: UISceneSession,
                     options: UIScene.ConnectionOptions) -> UISceneConfiguration {
        if let item = options.shortcutItem { QuickActions.hold(item.type) }
        let config = UISceneConfiguration(name: nil, sessionRole: session.role)
        config.delegateClass = SceneDelegate.self
        return config
    }
}

final class SceneDelegate: NSObject, UIWindowSceneDelegate {
    func windowScene(_ windowScene: UIWindowScene, performActionFor shortcutItem: UIApplicationShortcutItem,
                     completionHandler: @escaping (Bool) -> Void) {
        NotificationCenter.default.post(name: QuickActions.notification, object: shortcutItem.type)
        completionHandler(true)
    }
}
