import AVFoundation
import SwiftUI
import UIKit

/// The camera, reading one QR code. Calls `onCode` once with its text.
/// What the camera sees is never stored; the code's text goes only to the caller.
struct ScannerView: UIViewControllerRepresentable {
    let onCode: (String) -> Void

    func makeUIViewController(context: Context) -> ScannerController {
        let vc = ScannerController()
        vc.onCode = onCode
        return vc
    }

    func updateUIViewController(_ vc: ScannerController, context: Context) {}

    /// Whether this device has a camera that can scan (the Simulator has none).
    static var hasCamera: Bool { AVCaptureDevice.default(for: .video) != nil }
}

final class ScannerController: UIViewController, AVCaptureMetadataOutputObjectsDelegate {
    var onCode: ((String) -> Void)?
    private let session = AVCaptureSession()
    private var preview: AVCaptureVideoPreviewLayer?
    private var done = false
    private let queue = DispatchQueue(label: "mindflock.scanner")

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = .black
        guard let device = AVCaptureDevice.default(for: .video),
              let input = try? AVCaptureDeviceInput(device: device),
              session.canAddInput(input)
        else { return }
        session.addInput(input)
        let output = AVCaptureMetadataOutput()
        guard session.canAddOutput(output) else { return }
        session.addOutput(output)
        output.setMetadataObjectsDelegate(self, queue: .main)
        output.metadataObjectTypes = [.qr]
        let layer = AVCaptureVideoPreviewLayer(session: session)
        layer.videoGravity = .resizeAspectFill
        view.layer.addSublayer(layer)
        preview = layer
    }

    override func viewDidLayoutSubviews() {
        super.viewDidLayoutSubviews()
        preview?.frame = view.bounds
    }

    override func viewWillAppear(_ animated: Bool) {
        super.viewWillAppear(animated)
        queue.async { [session] in if !session.isRunning { session.startRunning() } }
    }

    override func viewWillDisappear(_ animated: Bool) {
        super.viewWillDisappear(animated)
        queue.async { [session] in if session.isRunning { session.stopRunning() } }
    }

    func metadataOutput(_ output: AVCaptureMetadataOutput, didOutput objects: [AVMetadataObject],
                        from connection: AVCaptureConnection) {
        guard !done, let code = objects.compactMap({ $0 as? AVMetadataMachineReadableCodeObject })
            .first(where: { $0.type == .qr })?.stringValue else { return }
        done = true
        queue.async { [session] in session.stopRunning() }
        onCode?(code)
    }
}

/// The camera area with its frame, or the words for why there is no camera.
struct CameraArea: View {
    let onCode: (String) -> Void
    @State private var access = AVCaptureDevice.authorizationStatus(for: .video)

    var body: some View {
        ZStack {
            RoundedRectangle(cornerRadius: Brand.radius * 2).fill(Brand.panel)
            content
            RoundedRectangle(cornerRadius: Brand.radius * 2)
                .strokeBorder(Brand.border, lineWidth: 1)
        }
        .aspectRatio(1, contentMode: .fit)
        .clipShape(RoundedRectangle(cornerRadius: Brand.radius * 2))
        .task {
            if access == .notDetermined, ScannerView.hasCamera {
                let granted = await AVCaptureDevice.requestAccess(for: .video)
                access = granted ? .authorized : .denied
            }
        }
    }

    @ViewBuilder private var content: some View {
        if !ScannerView.hasCamera {
            Text("No camera here. Paste the link instead.")
                .font(.body).foregroundStyle(Brand.muted).multilineTextAlignment(.center)
                .padding(Brand.s5)
        } else if access == .authorized {
            ScannerView(onCode: onCode)
            Viewfinder().padding(Brand.s6)
        } else if access == .notDetermined {
            ProgressView().tint(Brand.muted)
        } else {
            VStack(spacing: Brand.s3) {
                Text("Camera access is off for MindFlock.")
                    .font(.body).foregroundStyle(Brand.text)
                Text("Turn it on in Settings, or paste the link instead.")
                    .font(.footnote).foregroundStyle(Brand.muted)
                Button("Open Settings") {
                    if let url = URL(string: UIApplication.openSettingsURLString) { UIApplication.shared.open(url) }
                }
                .font(.body.weight(.semibold))
                .foregroundStyle(Brand.text)
            }
            .multilineTextAlignment(.center)
            .padding(Brand.s5)
        }
    }
}

/// Four corners marking where the code goes.
struct Viewfinder: View {
    var body: some View {
        GeometryReader { g in
            let s = min(g.size.width, g.size.height)
            let l = s * 0.18
            Path { p in
                for (x, y, dx, dy) in [(0.0, 0.0, 1.0, 1.0), (s, 0, -1, 1), (0, s, 1, -1), (s, s, -1, -1)] {
                    p.move(to: CGPoint(x: x + dx * l, y: y))
                    p.addLine(to: CGPoint(x: x, y: y))
                    p.addLine(to: CGPoint(x: x, y: y + dy * l))
                }
            }
            .stroke(Color.white.opacity(0.9), style: StrokeStyle(lineWidth: 3, lineCap: .round, lineJoin: .round))
            .frame(width: s, height: s)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
        }
        .accessibilityHidden(true)
    }
}
