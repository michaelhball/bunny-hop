import CoreImage
import Vision

let link = "bunnyhop://pair?host=192.168.1.10&port=47832&fp=" + String(repeating: "a", count: 64)
         + "&invite=" + String(repeating: "b", count: 43)
guard let image = PairingQR.image(for: link) else { fatalError("Could not render pairing code") }
let request = VNDetectBarcodesRequest()
request.symbologies = [.qr]
try VNImageRequestHandler(cgImage: image).perform([request])
precondition(request.results?.first?.payloadStringValue == link, "Pairing QR failed to decode")
print("Decoded the pairing link from the menu-bar app’s QR renderer.")
