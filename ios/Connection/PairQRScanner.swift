import AVFoundation
import SwiftUI
import UIKit

struct PairQRScanner: UIViewControllerRepresentable {
    let onCode: (String) -> Void
    let onCancel: () -> Void

    func makeUIViewController(context: Context) -> PairScannerController {
        PairScannerController(onCode: onCode, onCancel: onCancel)
    }

    func updateUIViewController(_ controller: PairScannerController, context: Context) {}
    static func dismantleUIViewController(_ controller: PairScannerController, coordinator: ()) { controller.stop() }
}

final class PairScannerController: UIViewController, AVCaptureMetadataOutputObjectsDelegate {
    private let capture = AVCaptureSession()
    private let queue = DispatchQueue(label: "dev.bunnyhop.qr.capture")
    private lazy var preview = AVCaptureVideoPreviewLayer(session: capture)
    private let message = UILabel()
    private let onCode: (String) -> Void
    private let onCancel: () -> Void
    private var active = true

    init(onCode: @escaping (String) -> Void, onCancel: @escaping () -> Void) {
        self.onCode = onCode; self.onCancel = onCancel
        super.init(nibName: nil, bundle: nil)
    }
    @available(*, unavailable)
    required init?(coder: NSCoder) { fatalError() }

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = .black
        preview.videoGravity = .resizeAspectFill
        view.layer.addSublayer(preview)
        let cancel = UIButton(type: .system)
        cancel.configuration = .gray()
        cancel.setTitle("Cancel", for: .normal)
        cancel.addTarget(self, action: #selector(cancelled), for: .touchUpInside)
        message.text = "Scan the QR code on your Mac"
        message.font = .preferredFont(forTextStyle: .headline)
        message.adjustsFontForContentSizeCategory = true
        message.numberOfLines = 0
        message.textAlignment = .center
        message.textColor = .white
        message.backgroundColor = UIColor.black.withAlphaComponent(0.7)
        message.layer.cornerRadius = 10
        message.clipsToBounds = true
        for control in [cancel, message] { control.translatesAutoresizingMaskIntoConstraints = false; view.addSubview(control) }
        NSLayoutConstraint.activate([
            cancel.leadingAnchor.constraint(equalTo: view.safeAreaLayoutGuide.leadingAnchor, constant: 16),
            cancel.topAnchor.constraint(equalTo: view.safeAreaLayoutGuide.topAnchor, constant: 12),
            cancel.heightAnchor.constraint(greaterThanOrEqualToConstant: 44),
            message.centerXAnchor.constraint(equalTo: view.safeAreaLayoutGuide.centerXAnchor),
            message.leadingAnchor.constraint(greaterThanOrEqualTo: view.safeAreaLayoutGuide.leadingAnchor, constant: 18),
            message.trailingAnchor.constraint(lessThanOrEqualTo: view.safeAreaLayoutGuide.trailingAnchor, constant: -18),
            message.bottomAnchor.constraint(equalTo: view.safeAreaLayoutGuide.bottomAnchor, constant: -20)
        ])
        Task {
            let allowed = await AVCaptureDevice.requestAccess(for: .video)
            guard active else { return }
            guard allowed else { message.text = "Allow Camera in Settings, or paste the pairing link."; return }
            prepare()
        }
    }

    private func prepare() {
        let session = capture
        queue.async { [weak self] in
            guard let self else { return }
            guard let camera = AVCaptureDevice.default(.builtInWideAngleCamera, for: .video, position: .back),
                  let input = try? AVCaptureDeviceInput(device: camera), session.canAddInput(input) else {
                DispatchQueue.main.async { self.message.text = "Camera unavailable. Paste the Mac pairing link instead." }
                return
            }
            session.beginConfiguration()
            session.addInput(input)
            let output = AVCaptureMetadataOutput()
            guard session.canAddOutput(output) else { session.commitConfiguration(); return }
            session.addOutput(output)
            output.setMetadataObjectsDelegate(self, queue: .main)
            guard output.availableMetadataObjectTypes.contains(.qr) else {
                session.commitConfiguration()
                DispatchQueue.main.async { self.message.text = "QR scanning is unavailable. Paste the Mac pairing link instead." }
                return
            }
            output.metadataObjectTypes = [.qr]
            session.commitConfiguration()
            session.startRunning()
            DispatchQueue.main.async { self.view.setNeedsLayout() }
        }
    }

    override func viewDidLayoutSubviews() {
        super.viewDidLayoutSubviews()
        preview.frame = view.bounds
        guard let connection = preview.connection, connection.isVideoOrientationSupported,
              let orientation = view.window?.windowScene?.interfaceOrientation else { return }
        switch orientation {
        case .landscapeLeft: connection.videoOrientation = .landscapeLeft
        case .landscapeRight: connection.videoOrientation = .landscapeRight
        case .portraitUpsideDown: connection.videoOrientation = .portraitUpsideDown
        default: connection.videoOrientation = .portrait
        }
    }

    func metadataOutput(_ output: AVCaptureMetadataOutput, didOutput objects: [AVMetadataObject],
                        from connection: AVCaptureConnection) {
        guard active, let code = (objects.first as? AVMetadataMachineReadableCodeObject)?.stringValue else { return }
        stop()
        onCode(code)
    }

    @objc private func cancelled() { guard active else { return }; stop(); onCancel() }
    func stop() {
        active = false
        let session = capture
        queue.async { if session.isRunning { session.stopRunning() } }
    }
}
