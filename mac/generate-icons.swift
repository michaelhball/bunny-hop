// Run from the repository root with: xcrun swift mac/generate-icons.swift
// Only artwork regeneration uses rsvg-convert (Homebrew librsvg).
import Foundation
import SwiftUI

func run(_ tool: String, _ arguments: [String]) throws {
    let task = Process()
    task.executableURL = URL(fileURLWithPath: tool)
    task.arguments = arguments
    try task.run()
    task.waitUntilExit()
    guard task.terminationStatus == 0 else {
        throw NSError(domain: tool, code: Int(task.terminationStatus))
    }
}

func svgPath(_ path: CGPath) -> String {
    var commands: [String] = []
    path.applyWithBlock { pointer in
        let element = pointer.pointee
        func point(_ i: Int) -> String { "\(element.points[i].x) \(element.points[i].y)" }
        switch element.type {
        case .moveToPoint: commands.append("M" + point(0))
        case .addLineToPoint: commands.append("L" + point(0))
        case .addQuadCurveToPoint: commands.append("Q" + point(0) + " " + point(1))
        case .addCurveToPoint: commands.append("C" + point(0) + " " + point(1) + " " + point(2))
        case .closeSubpath: commands.append("Z")
        @unknown default: fatalError("Unknown curve instruction")
        }
    }
    return commands.joined(separator: " ")
}

let mac = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
let art = mac.deletingLastPathComponent().appendingPathComponent("design/icons")
let assets = mac.appendingPathComponent("app/Assets")
let temporary = FileManager.default.temporaryDirectory.appendingPathComponent("bunny-hop-icons-" + UUID().uuidString)
let iconset = temporary.appendingPathComponent("BunnyHop.iconset")
try FileManager.default.createDirectory(at: iconset, withIntermediateDirectories: true)
defer { try? FileManager.default.removeItem(at: temporary) }
try FileManager.default.createDirectory(at: assets, withIntermediateDirectories: true)

func render(_ svg: URL, pixels: Int, to destination: URL) throws {
    try run("/usr/bin/env", ["rsvg-convert", "--width", String(pixels), "--height", String(pixels),
                             "--output", destination.path, svg.path])
}

let source = try String(contentsOf: art.appendingPathComponent("lift-off.svg"), encoding: .utf8)
// At 1024 px the rounded plate is 824 px wide, centered with a 100 px gutter.
let frame = CGRect(x: 12.5, y: 12.5, width: 103, height: 103)
let plate = RoundedRectangle(cornerRadius: 23, style: .continuous).path(in: frame)
let masked = """
<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="0 0 128 128">
  <defs><clipPath id="mac-plate"><path d="\(svgPath(plate.cgPath))"/></clipPath></defs>
  <g clip-path="url(#mac-plate)"><g transform="translate(12.5 12.5) scale(0.8046875)">\(source)</g></g>
</svg>
"""
let composite = temporary.appendingPathComponent("mac.svg")
try masked.write(to: composite, atomically: true, encoding: .utf8)
for size in [16, 32, 128, 256, 512] {
    for scale in [1, 2] {
        let suffix = scale == 2 ? "@2x" : ""
        try render(composite, pixels: size * scale, to: iconset.appendingPathComponent("icon_\(size)x\(size)\(suffix).png"))
    }
}
try run("/usr/bin/iconutil", ["-c", "icns", "-o", assets.appendingPathComponent("BunnyHop.icns").path, iconset.path])
for scale in [1, 2] {
    let suffix = scale == 2 ? "@2x" : ""
    try render(art.appendingPathComponent("lift-off-template.svg"), pixels: 18 * scale,
               to: assets.appendingPathComponent("BunnyHopMenuTemplate\(suffix).png"))
}
