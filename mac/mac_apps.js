// Inputs are data from the paired remote. Only existing foreground applications
// and their own windows are eligible. No URLs, commands or paths are accepted.
ObjC.import("AppKit");
ObjC.import("ApplicationServices");

const axWindows = new Map();
const browsers = new Set(["com.brave.Browser", "com.google.Chrome", "com.microsoft.edgemac"]);
const suggestions = new Map([
    ["com.tinyspeck.slackmacgap", "Slack"], ["com.openai.codex", "Codex"],
    ["com.anthropic.claudefordesktop", "Claude"], ["com.brave.Browser", "Brave Browser"],
    ["com.google.Chrome", "Google Chrome"]
]);
const text = value => ObjC.unwrap(value) || "";

function runningApps() {
    const running = $.NSWorkspace.sharedWorkspace.runningApplications;
    const apps = [];
    for (let i = 0; i < running.count; i++) {
        const app = running.objectAtIndex(i);
        if (Number(app.activationPolicy) !== 0 || app.isTerminated) continue;
        const pid = app.processIdentifier;
        const launch = Number(app.launchDate.timeIntervalSince1970).toFixed(3);
        const bundle = text(app.bundleIdentifier);
        apps.push({app, pid, launch, bundle, name: text(app.localizedName) || "Unnamed app"});
    }
    const counts = new Map();
    for (const app of apps) counts.set(app.bundle, (counts.get(app.bundle) || 0) + 1);
    for (const app of apps) {
        app.instance = app.pid + "_" + app.launch;
        app.id = app.bundle && counts.get(app.bundle) === 1 ? app.bundle : "process_" + app.instance;
    }
    return apps;
}

function readAX(element, key) {
    const result = Ref();
    const status = Number($.AXUIElementCopyAttributeValue(element, $(key), result));
    if (status !== 0) return null;
    return result[0];
}

function windowList(owner) {
    if (browsers.has(owner.bundle) && owner.id === owner.bundle) {
        const browser = Application(owner.bundle);
        return browser.windows().map(w => ({
            id: "browser_" + owner.instance + "_" + w.id(), name: w.name() || "Untitled window"
        }));
    }
    if (!$.AXIsProcessTrusted()) {
        throw Error("To choose individual windows, allow the app running the Mac bridge in System Settings → Privacy & Security → Accessibility, then reopen the picker. You can already pin the whole app.");
    }
    const element = $.AXUIElementCreateApplication(owner.pid);
    $.AXUIElementSetMessagingTimeout(element, 1);
    const result = Ref();
    const status = Number($.AXUIElementCopyAttributeValue(element, $("AXWindows"), result));
    if (status === -25212 || status === -25205) return []; // No value or unsupported.
    if (status !== 0) throw Error("This app could not provide its windows.");
    const windows = result[0];
    const previous = axWindows.get(owner.instance) || [];
    const current = [];
    for (let i = 0; i < windows.count; i++) {
        const window = windows.objectAtIndex(i);
        const known = previous.find(entry => $.CFEqual(entry.window, window));
        const id = known ? known.id : "ax_" + text($.NSUUID.UUID.UUIDString);
        current.push({id, window, name: text(readAX(window, "AXTitle")) || "Untitled window"});
    }
    axWindows.set(owner.instance, current);
    return current.map(({id, name}) => ({id, name}));
}

function activate(owner) {
    if (!owner.app.activateWithOptions($.NSApplicationActivateIgnoringOtherApps))
        throw Error("macOS could not activate this app.");
}

function focusWindow(owner, target) {
    if (browsers.has(owner.bundle) && owner.id === owner.bundle) {
        const prefix = "browser_" + owner.instance + "_";
        if (!target.startsWith(prefix) || !/^\d+$/.test(target.slice(prefix.length)))
            throw Error("This browser window has closed. Pin its replacement in Setup.");
        const browser = Application(owner.bundle);
        const w = browser.windows.byId(Number(target.slice(prefix.length)));
        if (!w.exists()) throw Error("This browser window has closed. Pin its replacement in Setup.");
        if (w.minimized()) w.minimized = false;
        w.index = 1;
        browser.activate();
        return;
    }
    const entry = (axWindows.get(owner.instance) || []).find(item => item.id === target);
    if (!entry || !readAX(entry.window, "AXRole"))
        throw Error("This window is unavailable. Pin it again in Setup.");
    const minimized = readAX(entry.window, "AXMinimized");
    if (minimized && ObjC.unwrap(minimized)) {
        if (Number($.AXUIElementSetAttributeValue(entry.window, $("AXMinimized"), $.kCFBooleanFalse)) !== 0)
            throw Error("This app could not restore its minimized window.");
    }
    activate(owner);
    if (Number($.AXUIElementPerformAction(entry.window, $("AXRaise"))) !== 0)
        throw Error("This app does not allow macOS to raise that window.");
}

function handleRequest(request) {
    const apps = runningApps();
    const live = new Set(apps.map(app => app.instance));
    for (const id of axWindows.keys()) if (!live.has(id)) axWindows.delete(id);
    if (request.op === "apps") {
        const items = apps.map(({id, name}) => ({id, name: suggestions.get(id) || name, running: true}));
        for (const [id, name] of suggestions) {
            if (apps.some(app => app.bundle === id)) continue;
            const url = $.NSWorkspace.sharedWorkspace.URLForApplicationWithBundleIdentifier($(id));
            if (text(url.path)) items.push({id, name, running: false});
        }
        return {items};
    }
    const owner = apps.find(app => app.id === request.app);
    if (!owner) {
        if (request.op === "focus" && !request.window && suggestions.has(request.app)) {
            const url = $.NSWorkspace.sharedWorkspace.URLForApplicationWithBundleIdentifier($(request.app));
            if (text(url.path) && $.NSWorkspace.sharedWorkspace.openURL(url)) return {};
        }
        throw Error("This app is no longer running.");
    }
    if (request.op === "windows") return {items: windowList(owner)};
    if (request.op === "focus") {
        if (request.window) focusWindow(owner, request.window);
        else activate(owner);
        return {};
    }
    throw Error("Unknown operation");
}
