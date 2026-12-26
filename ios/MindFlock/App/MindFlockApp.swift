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
                    if now == .active { Task { await model.tick(); await model.updatePreviews() } }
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
    func application(_ application: UIApplication,
                     didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        // Before launching ends, so an answer pressed on a locked phone (which
        // launches the app in the background) reaches the hub (T-157).
        NotificationHub.shared.start()
        return true
    }

    func application(_ application: UIApplication, didRegisterForRemoteNotificationsWithDeviceToken deviceToken: Data) {
        NotificationHub.shared.deviceToken(deviceToken)
    }

    func application(_ application: UIApplication, didFailToRegisterForRemoteNotificationsWithError error: Error) {
        // No push address (a simulator build without the push entitlement):
        // notifications come only while the app is open.
    }

    func application(_ application: UIApplication, didReceiveRemoteNotification userInfo: [AnyHashable: Any],
                     fetchCompletionHandler completionHandler: @escaping (UIBackgroundFetchResult) -> Void) {
        Task {
            let handled = await NotificationHub.shared.background(userInfo)
            completionHandler(handled ? .newData : .noData)
        }
    }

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
