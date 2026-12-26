// Draws the app icon's three 1024 px variants from the repo's own logo
// (backend/web/static/logo.png, the monochrome flock the desktop and the phone
// page show) in the 1.0 colours (frontend/src/styles/tokens.css):
//
//   light   the light text colour on the light panel
//   dark    the dark text colour on the dark background
//   tinted  light grey on black, for iOS to tint
//
// Run from the repo root:  swift ios/scripts/make_icons.swift
// No packages: AppKit and Core Graphics only.
import AppKit

let repo = FileManager.default.currentDirectoryPath
let logoPath = repo + "/backend/web/static/logo.png"
let outDir = repo + "/ios/MindFlock/Resources/Assets.xcassets/AppIcon.appiconset"

guard let logo = NSImage(contentsOfFile: logoPath),
      let mask = logo.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
    fatalError("can't read \(logoPath)")
}

func rgb(_ hex: UInt32) -> CGColor {
    CGColor(srgbRed: CGFloat((hex >> 16) & 0xff) / 255, green: CGFloat((hex >> 8) & 0xff) / 255,
            blue: CGFloat(hex & 0xff) / 255, alpha: 1)
}

func draw(_ name: String, background: CGColor, birds: CGColor) {
    let size = 1024
    let space = CGColorSpace(name: CGColorSpace.sRGB)!
    guard let ctx = CGContext(data: nil, width: size, height: size, bitsPerComponent: 8, bytesPerRow: 0,
                              space: space, bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue) else {
        fatalError("no context")
    }
    ctx.interpolationQuality = .high
    ctx.setFillColor(background)
    ctx.fill(CGRect(x: 0, y: 0, width: size, height: size))
    // The logo has little margin of its own; draw it at 74% so the flock
    // clears the icon's rounded corners.
    let side = CGFloat(size) * 0.74
    let rect = CGRect(x: (CGFloat(size) - side) / 2, y: (CGFloat(size) - side) / 2, width: side, height: side)
    // Recolour the logo in a layer of its own (its alpha is the shape), then
    // lay that layer on the background.
    guard let layer = CGContext(data: nil, width: size, height: size, bitsPerComponent: 8, bytesPerRow: 0,
                                space: space, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else {
        fatalError("no layer")
    }
    layer.interpolationQuality = .high
    layer.draw(mask, in: rect)
    layer.setBlendMode(.sourceIn)
    layer.setFillColor(birds)
    layer.fill(CGRect(x: 0, y: 0, width: size, height: size))
    guard let tinted = layer.makeImage() else { fatalError("no layer image") }
    ctx.draw(tinted, in: CGRect(x: 0, y: 0, width: size, height: size))
    guard let image = ctx.makeImage() else { fatalError("no image") }
    let rep = NSBitmapImageRep(cgImage: image)
    guard let png = rep.representation(using: .png, properties: [:]) else { fatalError("no png") }
    let path = outDir + "/" + name
    try! png.write(to: URL(fileURLWithPath: path))
    print("wrote \(path)")
}

draw("icon-light.png", background: rgb(0xffffff), birds: rgb(0x1c1d21))
draw("icon-dark.png", background: rgb(0x111214), birds: rgb(0xe4e5e9))
draw("icon-tinted.png", background: rgb(0x000000), birds: rgb(0xd8d8d8))
