import os
import SwiftUI

/// The 1.0 tokens (frontend/src/styles/tokens.css, the calm palette, SPEC
/// §4.3) as asset-catalog colours with a light and a dark value each. The
/// accent fills only the one primary button of a screen; state colours only
/// state.
enum Brand {
    static let background = Color("Background")
    static let panel = Color("Panel")
    static let border = Color("Border")
    static let text = Color("Text")
    static let muted = Color("Muted")
    static let accent = Color("AccentColor")
    static let accentInk = Color("AccentInk")
    static let attn = Color("Attn")
    static let danger = Color("Danger")

    /// The monochrome logo (backend/web/static/logo.png), tinted like text.
    static let logo = Image("Logo")

    // Spacing: the token scale's steps (--s1…--s6 = 4, 8, 12, 16, 24, 32).
    static let s1: CGFloat = 4
    static let s2: CGFloat = 8
    static let s3: CGFloat = 12
    static let s4: CGFloat = 16
    static let s5: CGFloat = 24
    static let s6: CGFloat = 32
    static let radius: CGFloat = 8
}

/// The one filled button of a screen.
struct PrimaryButton: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.body.weight(.semibold))
            .frame(maxWidth: .infinity, minHeight: 48)
            .foregroundStyle(Brand.accentInk)
            .background(Brand.accent.opacity(configuration.isPressed ? 0.8 : 1),
                        in: RoundedRectangle(cornerRadius: Brand.radius))
    }
}

/// Every other button: an outline in the border colour.
struct QuietButton: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.body)
            .frame(maxWidth: .infinity, minHeight: 48)
            .foregroundStyle(Brand.text)
            .background(Brand.panel.opacity(configuration.isPressed ? 0.6 : 1),
                        in: RoundedRectangle(cornerRadius: Brand.radius))
            .overlay(RoundedRectangle(cornerRadius: Brand.radius).stroke(Brand.border))
    }
}

/// Logging. Never pass a credential, a cookie, a ticket, a push secret or a
/// pairing link: nothing here takes them, and hosts are marked private.
enum Log {
    static let app = Logger(subsystem: "MindFlock", category: "app")
    static let pairing = Logger(subsystem: "MindFlock", category: "pairing")
    static let web = Logger(subsystem: "MindFlock", category: "web")
}
