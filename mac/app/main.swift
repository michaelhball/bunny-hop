import AppKit
import CoreImage

final class Companion: NSObject, NSApplicationDelegate, NSWindowDelegate, NSMenuDelegate {
    private let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
    private let menu = NSMenu()
    private let state = NSMenuItem(title: "Starting…", action: nil, keyEquivalent: "")
    private let connection = NSMenuItem()
    private var phone = ""
    private let input = Pipe()
    private let output = Pipe()
    private let bridge = Process()
    private var buffer = Data()
    private var panel: NSWindow?
    private var settingsWindow: SettingsWindow?
    private var service: NetService?
    private var expiry: Timer?
    private var menuStatusTimer: Timer?
    private var displayedLink: String?
    private var networkLinks = [String]()
    private weak var pairingImage: NSImageView?
    private var needsInitialPairingCheck = true
    private var pairingRequested = false

    func applicationDidFinishLaunching(_ notification: Notification) {
        let mark = NSImage(named: "BunnyHopMenuTemplate")
        mark?.isTemplate = true
        mark?.size = NSSize(width: 18, height: 18)
        item.button?.image = mark
        item.button?.setAccessibilityLabel("bunny hop")
        item.button?.toolTip = "bunny hop"
        menu.delegate = self
        menu.addItem(state)
        menu.addItem(.separator())
        connection.target = self
        menu.addItem(connection)
        updateConnection()
        entry("Settings…", #selector(settings), key: ",")
        menu.addItem(.separator())
        let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? ""
        menu.addItem(withTitle: "Version " + version, action: nil, keyEquivalent: "")
        entry("Quit bunny hop", #selector(quit))
        item.menu = menu
        let resources = Bundle.main.resourceURL!
        bridge.executableURL = resources.appendingPathComponent("runtime/bin/python3")
        bridge.arguments = ["-E", "-s", "-B", "-u", resources.appendingPathComponent("bridge/companion.py").path]
        bridge.environment = ["HOME": NSHomeDirectory(), "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
                              "LANG": "en_US.UTF-8"]
        bridge.standardInput = input
        bridge.standardOutput = output
        output.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let bytes = handle.availableData
            if bytes.isEmpty { handle.readabilityHandler = nil; return }
            DispatchQueue.main.async { self?.receive(bytes) }
        }
        bridge.terminationHandler = { [weak self] _ in
            DispatchQueue.main.async {
                self?.service?.stop()
                self?.state.image = nil
                self?.state.title = "Bridge stopped · quit and reopen bunny hop"
                self?.connection.action = nil
            }
        }
        do { try bridge.run() } catch { state.title = error.localizedDescription }
    }

    private func entry(_ title: String, _ action: Selector, key: String = "") {
        let entry = menu.addItem(withTitle: title, action: action, keyEquivalent: key)
        entry.target = self
    }
    func menuWillOpen(_ menu: NSMenu) {
        send("status")
        menuStatusTimer?.invalidate()
        let timer = Timer(timeInterval: 2, repeats: true) { [weak self] _ in self?.send("status") }
        RunLoop.main.add(timer, forMode: .common)
        menuStatusTimer = timer
    }
    func menuDidClose(_ menu: NSMenu) { menuStatusTimer?.invalidate(); menuStatusTimer = nil }
    private func send(_ line: String) {
        guard bridge.isRunning else { return }
        try? input.fileHandleForWriting.write(contentsOf: Data((line + "\n").utf8))
    }
    private func receive(_ data: Data) {
        buffer.append(data)
        while let end = buffer.firstIndex(of: 10) {
            let line = Data(buffer[..<end])
            buffer.removeSubrange(...end)
            guard let json = (try? JSONSerialization.jsonObject(with: line)) as? [String: Any] else { continue }
            if let name = json["service"] as? String, let port = json["port"] as? Int32 {
                service = NetService(domain: "local.", type: "_bunny-hop._tcp.", name: name, port: port)
            }
            if let addresses = json["addresses"] as? [String] {
                settingsWindow?.addresses.values = addresses
            }
            if let name = json["phone"] as? String {
                if phone.isEmpty && !name.isEmpty { service?.publish() }
                if !phone.isEmpty && name.isEmpty { service?.stop() }
                phone = name
                let online = json["connected"] as? Bool == true
                state.title = name.isEmpty ? "Ready to pair" : name + (online ? " · Connected" : " paired · Offline")
                state.image = name.isEmpty ? nil : NSImage(named: online ? NSImage.statusAvailableName : NSImage.statusNoneName)
                updateConnection()
                if needsInitialPairingCheck {
                    needsInitialPairingCheck = false
                    if name.isEmpty { pair() }
                }
            }
            if json["paired"] as? Bool == true { panel?.close() }
            if let error = json["error"] as? String {
                let wasPairing = pairingRequested
                pairingRequested = false
                state.title = error
                state.image = nil
                if wasPairing {
                    let alert = NSAlert()
                    alert.messageText = "Pair your phone"
                    alert.informativeText = error
                    NSApp.activate(ignoringOtherApps: true)
                    alert.runModal()
                }
            }
            if let networks = json["networks"] as? [[String: String]] {
                pairingRequested = false
                showPairing(networks)
            }
        }
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        guard !needsInitialPairingCheck else { return true }
        if let settingsWindow, settingsWindow.isVisible || settingsWindow.isMiniaturized {
            settingsWindow.present()
            return true
        }
        if phone.isEmpty { pair() } else { item.button?.performClick(nil) }
        return true
    }

    private func updateConnection() {
        connection.title = phone.isEmpty ? "Pair phone…" : "Disconnect…"
        connection.action = phone.isEmpty ? #selector(pair) : #selector(disconnect)
    }

    @objc func pair() {
        guard phone.isEmpty else { return }
        if let panel {
            NSApp.activate(ignoringOtherApps: true)
            panel.makeKeyAndOrderFront(nil)
            return
        }
        guard bridge.isRunning, !pairingRequested else { return }
        pairingRequested = true
        send("pair")
    }
    private func showPairing(_ networks: [[String: String]]) {
        let image = NSImageView()
        pairingImage = image
        image.imageScaling = .scaleProportionallyUpOrDown
        image.wantsLayer = true
        image.layer?.backgroundColor = NSColor.white.cgColor
        let title = NSTextField(labelWithString: "Pair your phone")
        title.font = .systemFont(ofSize: 24, weight: .semibold)
        let hint = NSTextField(wrappingLabelWithString: "Connect your phone to the same local network and tap Scan Mac QR code in bunny hop. This code works once and expires in 3 minutes.")
        hint.preferredMaxLayoutWidth = 300
        let copy = NSButton(title: "Copy pairing link", target: self, action: #selector(copyLink))
        networkLinks = networks.compactMap { $0["link"] }
        guard networkLinks.count == networks.count, let first = networkLinks.first, displayQR(first) else {
            state.title = "Could not render QR code. Try pairing again."
            return
        }
        var views: [NSView] = [title]
        if networks.count > 1 {
            let picker = NSPopUpButton()
            picker.setAccessibilityLabel("Local network")
            for entry in networks {
                picker.addItem(withTitle: "\(entry["interface"] ?? "") · \(entry["host"] ?? "")")
            }
            picker.target = self
            picker.action = #selector(changeNetwork(_:))
            views.append(picker)
        }
        views.append(contentsOf: [image, hint, copy])
        let stack = NSStackView(views: views)
        stack.orientation = .vertical
        stack.alignment = .centerX
        stack.spacing = 16
        stack.edgeInsets = NSEdgeInsets(top: 22, left: 22, bottom: 22, right: 22)
        image.widthAnchor.constraint(equalToConstant: 272).isActive = true
        image.heightAnchor.constraint(equalToConstant: 272).isActive = true
        let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 364, height: networks.count > 1 ? 535 : 490),
                              styleMask: [.titled, .closable], backing: .buffered, defer: false)
        window.title = "bunny hop"
        window.contentView = stack
        window.delegate = self
        window.isReleasedWhenClosed = false
        window.center()
        panel = window
        NSApp.activate(ignoringOtherApps: true)
        window.makeKeyAndOrderFront(nil)
        expiry?.invalidate()
        expiry = Timer.scheduledTimer(withTimeInterval: 180, repeats: false) { [weak window] _ in window?.close() }
    }
    private func displayQR(_ link: String) -> Bool {
        guard let bitmap = PairingQR.image(for: link), let pairingImage else { return false }
        pairingImage.image = NSImage(cgImage: bitmap, size: NSSize(width: bitmap.width, height: bitmap.height))
        displayedLink = link
        return true
    }
    @objc func changeNetwork(_ sender: NSPopUpButton) {
        let index = sender.indexOfSelectedItem
        guard networkLinks.indices.contains(index) else { return }
        if !displayQR(networkLinks[index]) { panel?.close(); state.title = "Try pairing again." }
    }
    @objc func copyLink() {
        guard let link = displayedLink else { return }
        let board = NSPasteboard.general
        board.clearContents()
        board.setString(link, forType: .string)
        board.setData(Data(), forType: NSPasteboard.PasteboardType("org.nspasteboard.ConcealedType"))
    }
    func windowWillClose(_ notification: Notification) {
        expiry?.invalidate()
        displayedLink = nil
        networkLinks.removeAll()
        panel = nil
        send("cancel")
    }
    @objc func settings() {
        let window = settingsWindow ?? SettingsWindow { [weak self] in self?.send("addresses") }
        settingsWindow = window
        window.present()
    }
    @objc func disconnect() {
        let alert = NSAlert()
        alert.messageText = "Disconnect " + phone + "?"
        alert.informativeText = "Scan a new QR code to reconnect. Your buttons stay on your phone."
        alert.addButton(withTitle: "Cancel")
        alert.addButton(withTitle: "Disconnect")
        if alert.runModal() == .alertSecondButtonReturn { panel?.close(); send("revoke") }
    }
    @objc func quit() { NSApp.terminate(nil) }
    func applicationWillTerminate(_ notification: Notification) {
        service?.stop()
        output.fileHandleForReading.readabilityHandler = nil
        try? input.fileHandleForWriting.close()
    }
}
let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let companion = Companion()
app.delegate = companion
app.run()
