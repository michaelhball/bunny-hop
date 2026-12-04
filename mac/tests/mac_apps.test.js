const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");

function fixture(bundle) {
    // Model the public AX and browser APIs at their boundary, including two
    // windows with identical titles and a title change after discovery.
    const windows = [1, 2].map(n => ({number: n, title: "Untitled", alive: true}));
    const owner = {
        bundleIdentifier: bundle, localizedName: "Demo", launchDate: {timeIntervalSince1970: 123},
        processIdentifier: 42, activationPolicy: "0", isTerminated: false,
        activateWithOptions: () => true
    };
    let focused = 0, serial = 0, trusted = true;
    const running = [owner];
    const array = entries => ({count: entries.length, objectAtIndex: i => entries[i]});
    const $ = Object.assign(x => x, {
        CFRunLoopRunInMode() {},
        NSRunningApplication: {runningApplicationsWithBundleIdentifier: id =>
            array(running.filter(app => app.bundleIdentifier === id))},
        NSWorkspace: {sharedWorkspace: {get runningApplications() { return array(running); },
            URLForApplicationWithBundleIdentifier: () => ({path: null})}},
        AXIsProcessTrusted: () => trusted, AXUIElementCreateApplication: () => owner,
        AXUIElementSetMessagingTimeout: () => 0, CFEqual: (a, b) => a === b,
        AXUIElementCopyAttributeValue: (element, key, out) => {
            if (element.alive === false) return -25202;
            out[0] = ({AXWindows: array(windows.filter(w => w.alive)), AXRole: "AXWindow",
                AXTitle: element.title, AXMinimized: false})[key];
            return 0;
        },
        AXUIElementPerformAction: w => { focused = w.number; return 0; },
        NSUUID: {get UUID() { return {UUIDString: String(++serial)}; }}
    });
    function browserWindow(w) {
        return {id: () => w.number, name: () => w.title, exists: () => w.alive, minimized: () => false,
                set index(value) { assert.equal(value, 1); focused = w.number; }};
    }
    let active = false;
    const browser = {windows: () => windows.filter(w => w.alive).map(browserWindow), frontmost: () => active,
        // Activation can restore the previous Space's window.
        activate() { active = true; focused = 1; }};
    Object.defineProperty(browser.windows, "0", {get: () => browserWindow(windows.find(w => w.number === focused))});
    browser.windows.byId = id => browserWindow(windows.find(w => w.number === id));
    const env = vm.createContext({ObjC: {import() {}, unwrap: v => v}, $, Ref: () => ({}), Application: () => browser});
    vm.runInContext(fs.readFileSync(path.join(__dirname, "../mac_apps.js"), "utf8"), env);
    return {windows, quit: () => { owner.isTerminated = true; },
            duplicate: () => running.push({...owner, processIdentifier: 43}),
            request: env.handleRequest,
            call: (op, window) => env.handleRequest({op, window, app: bundle}),
            focused: () => focused, denyAX: () => { trusted = false; }};
}

for (const bundle of ["org.example.notes", "com.brave.Browser"]) {
    test(bundle + " selects by identity across duplicate titles, renames and closure", () => {
        const f = fixture(bundle);
        const initial = f.call("windows").items;
        assert.notEqual(initial[0].id, initial[1].id);
        f.windows[1].title = "Renamed";
        const next = f.call("windows").items;
        assert.equal(next[1].id, initial[1].id);
        f.call("focus", initial[1].id);
        assert.equal(f.focused(), 2);
        f.windows[1].alive = false;
        assert.throws(() => f.call("focus", initial[1].id));
    });
}
test("a same-title replacement in the same Brave process needs its own pin", () => {
    const f = fixture("com.brave.Browser");
    const old = f.call("windows").items[1];
    f.call("focus", old.id);
    f.windows[1].alive = false;
    f.windows.push({number: 3, title: old.name, alive: true});

    const replacement = f.call("windows").items[1];
    assert.equal(replacement.name, old.name);
    assert.notEqual(replacement.id, old.id);
    assert.throws(() => f.call("focus", old.id), /window has closed/);
    f.call("focus", replacement.id);
    assert.equal(f.focused(), 3);
});
test("whole-app activation works without Accessibility permission", () => {
    const f = fixture("org.example.notes");
    f.denyAX();
    assert.throws(() => f.call("windows"), /Accessibility/);
    f.call("focus");
});
test("a bundle pin stays ambiguous while two regular instances are running", () => {
    const f = fixture("org.example.notes");
    f.duplicate();
    const apps = f.call("apps").items;
    assert.equal(apps.length, 2);
    assert.notEqual(apps[0].id, apps[1].id);
    assert.throws(() => f.call("focus"), /app is closed/);
    f.request({op: "focus", app: apps[1].id});
});
test("the open-app list refreshes after quit and an existing pin reports closure", () => {
    const f = fixture("com.google.Chrome");
    const window = f.call("windows").items[0].id;
    assert.equal(f.call("apps").items.length, 1);
    f.quit();
    assert.equal(f.call("apps").items.length, 0);
    for (const target of [undefined, window]) assert.throws(() => f.call("focus", target), /app is closed/);
    assert.equal(f.focused(), 0);
});

test("a native chat link is addressed to the live PID and accepts an empty success reply", () => {
    let received, activated = false;
    const descriptor = {
        descriptorWithProcessIdentifier(pid) { assert.equal(pid, 42); return pid; },
        descriptorWithString: s => s,
        appleEventWithEventClassEventIDTargetDescriptorReturnIDTransactionID(cls, id, pid) {
            assert.deepEqual([cls, id, pid], [0x4755524c, 0x4755524c, 42]);
            return {setParamDescriptorForKeyword(link) { received = link; },
                sendEventWithOptionsTimeoutError() {
                    return {descriptorType: 0x61657674, paramDescriptorForKeyword: () => ({})};
                }};
        }
    };
    const $ = Object.assign(s => s, {NSAppleEventDescriptor: descriptor});
    const env = vm.createContext({ObjC: {import() {}}, $});
    vm.runInContext(fs.readFileSync(path.join(__dirname, "../mac_apps.js"), "utf8"), env);
    const link = "codex://threads/12345678-1234-1234-1234-123456789abc";
    env.openChat({pid: 42, app: {activateWithOptions() { activated = true; return true; }}}, link);
    assert.equal(received, link);
    assert.equal(activated, true);
});
test("Slack picks its To-dos control and obtains channel IDs from the workspace URL", () => {
    const todo = {AXRole: "AXRadioButton", AXTitle: "To-dos"};
    const link = {AXRole: "AXWebArea", AXURL: {absoluteString: "https://app.slack.com/client/T123/C456"}};
    const window = {AXRole: "AXWindow", AXTitle: "build (Channel)", AXChildren: [link, todo]};
    const app = {AXFocusedWindow: window};
    let selected;
    const $ = Object.assign(x => x, {
        AXIsProcessTrusted: () => true, AXUIElementCreateApplication: () => app, AXUIElementSetMessagingTimeout() {},
        AXUIElementCopyAttributeValue(node, name, out) {
            assert.ok(!node.ref, "AX calls require native objects");
            let value = node[name];
            if (value === undefined) return -25212;
            if (Array.isArray(value)) { const list = value; value = {count: list.length, objectAtIndex: i => list[i]}; }
            out[0] = {ref: value};
            return 0;
        },
        AXUIElementPerformAction(node, action) { assert.equal(action, "AXPress"); selected = node; return 0; }
    });
    const env = vm.createContext({ObjC: {import() {}, unwrap: v => v, castRefToObject: v => v.ref}, $, Ref: () => ({})});
    vm.runInContext(fs.readFileSync(path.join(__dirname, "../mac_apps.js"), "utf8"), env);
    const owner = {pid: 42, app: {activateWithOptions: () => true}};
    assert.equal(env.slackNavigation(owner, false).url, "slack://channel?team=T123&id=C456");
    env.slackNavigation(owner, true);
    assert.equal(selected, todo);
});
