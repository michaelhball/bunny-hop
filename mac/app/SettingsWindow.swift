import ApplicationServices
import SwiftUI

final class SettingsWindow: NSWindow {
    let addresses = MacAddresses()

    init(refresh: @escaping () -> Void) {
        super.init(contentRect: NSRect(x: 0, y: 0, width: 460, height: 256),
                   styleMask: [.titled, .closable, .miniaturizable], backing: .buffered, defer: false)
        title = "Settings"
        isReleasedWhenClosed = false
        contentViewController = NSHostingController(rootView: PermissionSettings(addresses: addresses, refresh: refresh))
        setContentSize(NSSize(width: 460, height: 256))
        center()
        setFrameAutosaveName("BunnyHopSettings")
        let close = standardWindowButton(.closeButton)
        close?.keyEquivalent = "w"
        close?.keyEquivalentModifierMask = .command
    }

    func present() {
        NSApp.activate(ignoringOtherApps: true)
        if isMiniaturized { deminiaturize(nil) }
        makeKeyAndOrderFront(nil)
    }
}

final class MacAddresses: ObservableObject {
    @Published var values: [String]?
}

private struct PermissionSettings: View {
    @ObservedObject var addresses: MacAddresses
    let refresh: () -> Void
    @State private var accessibilityAllowed = AXIsProcessTrusted()

    var body: some View {
        Form {
            Section("Connection") {
                LabeledContent("Mac address") {
                    Text(addresses.values.map { $0.isEmpty ? "Unavailable" : $0.joined(separator: ", ") } ?? "Looking up…")
                        .monospacedDigit()
                        .textSelection(.enabled)
                }
            }
            Section("Permissions") {
                LabeledContent {
                    Button("Open Settings…") {
                        if !AXIsProcessTrusted() {
                            _ = AXIsProcessTrustedWithOptions(["AXTrustedCheckOptionPrompt": true] as CFDictionary)
                        }
                        openPrivacy("Accessibility")
                    }
                    .accessibilityLabel("Open Accessibility in System Settings")
                } label: {
                    VStack(alignment: .leading, spacing: 3) {
                        HStack(spacing: 8) {
                            Text("Accessibility")
                            Text(accessibilityAllowed ? "Allowed" : "Off")
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
                        Text("Focus individual app windows.")
                            .font(.callout)
                            .foregroundStyle(.secondary)
                    }
                }
                LabeledContent {
                    Button("Open Settings…") { openPrivacy("Automation") }
                        .accessibilityLabel("Open Automation in System Settings")
                } label: {
                    VStack(alignment: .leading, spacing: 3) {
                        Text("Automation")
                        Text("Switch iTerm tabs and browser windows.")
                            .font(.callout)
                            .foregroundStyle(.secondary)
                    }
                }
            }
        }
        .formStyle(.grouped)
        .onReceive(NotificationCenter.default.publisher(for: NSWindow.didBecomeKeyNotification)) { _ in
            accessibilityAllowed = AXIsProcessTrusted()
            refresh()
        }
        .onAppear(perform: refresh)
    }

    private func openPrivacy(_ pane: String) {
        if let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_" + pane) {
            NSWorkspace.shared.open(url)
        }
    }
}
