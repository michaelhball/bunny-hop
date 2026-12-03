import CoreImage

enum PairingQR {
    static func image(for link: String) -> CGImage? {
        guard let filter = CIFilter(name: "CIQRCodeGenerator") else { return nil }
        filter.setValue(Data(link.utf8), forKey: "inputMessage")
        filter.setValue("M", forKey: "inputCorrectionLevel")
        guard let code = filter.outputImage else { return nil }
        let bounds = code.extent.insetBy(dx: -4, dy: -4)
        let white = CIImage(color: CIColor(red: 1, green: 1, blue: 1)).cropped(to: bounds)
        let padded = code.composited(over: white).transformed(by: CGAffineTransform(scaleX: 6, y: 6))
        return CIContext().createCGImage(padded, from: padded.extent)
    }
}
