// Inputs are data from the paired remote. Only existing foreground applications
// and their own windows are eligible. No URLs, commands or paths are accepted.
ObjC.import("AppKit");
ObjC.import("ApplicationServices");

const axWindows = new Map();
const browsers = new Set(["com.brave.Browser", "com.google.Chrome", "com.microsoft.edgemac"]);
const text = value => ObjC.unwrap(value) || "";

function runningApps(bundle) {
    // AppKit keeps this snapshot until the main run loop advances. Our worker
    // blocks on stdin between requests, so process pending events without waiting.
    $.CFRunLoopRunInMode($.kCFRunLoopDefaultMode, 0, false);
    const running = bundle ? $.NSRunningApplication.runningApplicationsWithBundleIdentifier($(bundle))
                           : $.NSWorkspace.sharedWorkspace.runningApplications;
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

function appIcon(owner, id) {
    const workspace = $.NSWorkspace.sharedWorkspace;
    const url = owner ? owner.app.bundleURL : workspace.URLForApplicationWithBundleIdentifier($(id));
    if (!text(url.path)) throw Error("This app’s icon is unavailable.");
    const icon = workspace.iconForFile(url.path);
    const size = 96;
    const bitmap = $.NSBitmapImageRep.alloc
        .initWithBitmapDataPlanesPixelsWidePixelsHighBitsPerSampleSamplesPerPixelHasAlphaIsPlanarColorSpaceNameBytesPerRowBitsPerPixel(
            null, size, size, 8, 4, true, false, $.NSDeviceRGBColorSpace, 0, 0);
    $.NSGraphicsContext.saveGraphicsState;
    try {
        $.NSGraphicsContext.setCurrentContext($.NSGraphicsContext.graphicsContextWithBitmapImageRep(bitmap));
        icon.drawInRectFromRectOperationFraction($.NSMakeRect(0, 0, size, size), $.NSZeroRect,
                                                $.NSCompositingOperationSourceOver, 1);
    } finally {
        $.NSGraphicsContext.restoreGraphicsState;
    }
    const png = bitmap.representationUsingTypeProperties($.NSBitmapImageFileTypePNG, $({}));
    return {png: text(png.base64EncodedStringWithOptions(0))};
}

function openChat(owner, url) {
    // Address the existing process. Launch Services may otherwise start an app
    // that quit between discovery and delivery of its deep link.
    const ae = $.NSAppleEventDescriptor;
    const getURL = 0x4755524c; // 'GURL'
    const event = ae.appleEventWithEventClassEventIDTargetDescriptorReturnIDTransactionID(
        getURL, getURL, ae.descriptorWithProcessIdentifier(owner.pid), -1, 0);
    event.setParamDescriptorForKeyword(ae.descriptorWithString($(url)), 0x2d2d2d2d); // direct object
    const reply = event.sendEventWithOptionsTimeoutError($.NSAppleEventSendWaitForReply, 2, null);
    // JXA wraps a native nil in a truthy object, including absent error descriptors.
    if (!Number(reply.descriptorType) || Number(reply.paramDescriptorForKeyword(0x6572726e).int32Value)) {
        throw Error("Couldn’t open this chat. Check Automation permissions on your Mac.");
    }
    activate(owner);
}

function focusWindow(owner, target) {
    if (browsers.has(owner.bundle) && owner.id === owner.bundle) {
        const prefix = "browser_" + owner.instance + "_";
        if (!target.startsWith(prefix) || !/^\d+$/.test(target.slice(prefix.length)))
            throw Error("This browser window has closed. Pin its replacement in Settings.");
        const browser = Application(owner.bundle);
        const w = browser.windows.byId(Number(target.slice(prefix.length)));
        if (!w.exists()) throw Error("This browser window has closed. Pin its replacement in Settings.");
        // Activate first so a window on the old Space cannot replace the
        // requested one when macOS brings the app forward.
        browser.activate();
        if (w.minimized()) w.minimized = false;
        w.index = 1;
        for (let i = 0; i < 24; i++) {
            if (browser.frontmost() && String(browser.windows[0].id()) === String(w.id())) return;
            delay(0.035);
        }
        throw Error("macOS couldn’t bring that browser window forward. Try the button again.");
    }
    const entry = (axWindows.get(owner.instance) || []).find(item => item.id === target);
    if (!entry || !readAX(entry.window, "AXRole"))
        throw Error("This window is unavailable. Pin it again in Settings.");
    const minimized = readAX(entry.window, "AXMinimized");
    if (minimized && ObjC.unwrap(minimized)) {
        if (Number($.AXUIElementSetAttributeValue(entry.window, $("AXMinimized"), $.kCFBooleanFalse)) !== 0)
            throw Error("This app could not restore its minimized window.");
    }
    activate(owner);
    if (Number($.AXUIElementPerformAction(entry.window, $("AXRaise"))) !== 0)
        throw Error("This app does not allow macOS to raise that window.");
}

let dictationTarget = null;

function sendTarget() {
    if (!$.AXIsProcessTrusted()) throw Error("Allow bunnyhop in Mac Accessibility settings to send dictation.");
    const preferences = $.NSUserDefaults.alloc.initWithSuiteName($("com.superduper.superwhisper"));
    const raw = preferences.stringForKey($("KeyboardShortcuts_sendDictation"));
    let binding;
    try { binding = JSON.parse(text(raw)); } catch (_) {}
    if (!binding || binding.carbonKeyCode !== 80 || binding.carbonModifiers !== 6912 ||
        binding.doubleTap || binding.tripleTap || (binding.mouseButtonNumbers || []).length ||
        (binding.modifierKeyCodes || []).some(key => ![59, 58, 56, 55].includes(key))) {
        throw Error("In Superwhisper → Shortcuts, set Send to Control–Option–Shift–Command–F19.");
    }
    $.CFRunLoopRunInMode($.kCFRunLoopDefaultMode, 0, false);
    const front = $.NSWorkspace.sharedWorkspace.frontmostApplication;
    const app = front.processIdentifier ? $.AXUIElementCreateApplication(front.processIdentifier) : null;
    if (app) $.AXUIElementSetMessagingTimeout(app, 0.6);
    const window = app && readAX(app, "AXFocusedWindow");
    const field = app && readAX(app, "AXFocusedUIElement");
    if (!window) throw Error("Focus the Mac window where you want to send your dictation.");
    return {window, field};
}

function dictationShortcut(op) {
    const current = sendTarget();
    if (op === "prepareSend") {
        dictationTarget = current;
        return {};
    }
    const original = dictationTarget;
    dictationTarget = null;
    if (!original || !$.CFEqual(original.window, current.window) ||
        (original.field && (!current.field || !$.CFEqual(original.field, current.field)))) {
        throw Error("The focused Mac window or field changed. Automatic Return was skipped.");
    }
    // Send is Superwhisper's native finish-and-submit command. It owns the paste and Return timing.
    const source = $.CGEventSourceCreate(1);
    const mods = [[59, 1 << 18], [58, 1 << 19], [56, 1 << 17], [55, 1 << 20]];
    let flags = 0;
    function post(key, down, modifier) {
        const event = $.CGEventCreateKeyboardEvent(source, key, down);
        if (modifier) $.CGEventSetType(event, 12); // kCGEventFlagsChanged
        $.CGEventSetFlags(event, flags);
        $.CGEventPost(0, event);
    }
    for (const [key, mask] of mods) { flags |= mask; post(key, true, true); }
    post(80, true, false);
    post(80, false, false);
    for (const [key, mask] of mods.reverse()) { flags &= ~mask; post(key, false, true); }
    return {};
}

function slackAttribute(node, key) {
    const value = readAX(node, key);
    return value ? ObjC.castRefToObject(value) : null;
}

function slackNavigation(owner, todos) {
    if (!$.AXIsProcessTrusted()) throw Error("Allow bunnyhop in Mac Accessibility settings to use Slack navigation.");
    const app = $.AXUIElementCreateApplication(owner.pid);
    $.AXUIElementSetMessagingTimeout(app, 0.6);
    const window = slackAttribute(app, "AXFocusedWindow") || slackAttribute(app, "AXMainWindow");
    if (!window) throw Error("Open a Slack workspace window first.");
    const queue = [window];
    const skip = new Set(["AXTextArea", "AXTextField", "AXSecureTextField", "AXStaticText", "AXList", "AXTable", "AXRow", "AXCell"]);
    for (let i = 0; i < queue.length && i < 1400; i++) {
        const node = queue[i], role = text(slackAttribute(node, "AXRole"));
        if (skip.has(role)) continue;
        if (!todos && role === "AXWebArea") {
            const url = slackAttribute(node, "AXURL");
            const address = url && text(url.absoluteString);
            const team = address && /^https:\/\/app\.slack\.com\/client\/(T[A-Z0-9]{2,31})(?:\/|$)/.exec(address);
            if (team) {
                const channel = /^https:\/\/app\.slack\.com\/client\/T[A-Z0-9]+\/([CG][A-Z0-9]{2,31})(?:[/?#]|$)/.exec(address);
                const title = text(slackAttribute(window, "AXTitle")).match(/^(.{1,100}) \(Channel\)/i);
                return {team: team[1], url: channel ? "slack://channel?team=" + team[1] + "&id=" + channel[1] : "",
                        name: channel && title ? title[1] : "Slack channel"};
            }
        }
        if (todos && ["AXRadioButton", "AXTab", "AXButton"].includes(role) &&
            ["AXTitle","AXDescription"].some(key => /^to[-‑ ]?dos$/i.test(text(slackAttribute(node, key))))) {
            activate(owner);
            if (Number($.AXUIElementPerformAction(node, $("AXPress"))) !== 0) throw Error("Slack couldn’t open To-dos.");
            return {};
        }
        const children = slackAttribute(node, "AXChildren");
        if (children) for (let j = 0; j < children.count && queue.length < 1800; j++) queue.push(children.objectAtIndex(j));
    }
    throw Error(todos ? "Show To-dos in Slack’s navigation bar, then tap again." : "Open your workspace in the Mac Slack app first.");
}

function handleRequest(request) {
    if (request.op === "prepareSend" || request.op === "dictationSend") return dictationShortcut(request.op);
    // Most pins identify one bundle. Leave full enumeration and AX cache cleanup
    // to discovery; process-specific pins still resolve against the full list.
    const byBundle = request.app && !request.app.startsWith("process_") &&
        ["focus", "chat", "icon", "slackTodos", "slackLocation"].includes(request.op);
    const apps = runningApps(byBundle ? request.app : null);
    if (!byBundle) {
        const live = new Set(apps.map(app => app.instance));
        for (const id of axWindows.keys()) if (!live.has(id)) axWindows.delete(id);
    }
    if (request.op === "apps") {
        return {items: apps.map(({id, name}) => ({id, name, running: true}))};
    }
    const owner = request.app ? apps.find(app => app.id === request.app) : apps.find(app => app.name === request.name);
    if (request.op === "icon") return appIcon(owner, request.app);
    if (!owner) throw Error("This app is closed. Open it on your Mac to use this button.");
    if (request.op === "slackTodos" || request.op === "slackLocation") return slackNavigation(owner, request.op === "slackTodos");
    if (request.op === "chat") { openChat(owner, request.url); return {}; }
    if (request.op === "windows") return {items: windowList(owner)};
    if (request.op === "focus") {
        if (request.window) focusWindow(owner, request.window);
        else activate(owner);
        return {};
    }
    throw Error("Unknown operation");
}
