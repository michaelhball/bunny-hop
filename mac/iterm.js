// Invoked by the local bridge through JavaScript for Automation.
function accessTab(argv) {
    const app = Application("com.googlecode.iterm2");
    if (!app.running()) throw Error("Open iTerm and try again.");
    if (argv.length && app.frontmost()) {
        const session = app.currentWindow.currentSession;
        if (session.id() === argv[0]) return session.tty();
    }
    if (argv.length === 3 && argv[1] !== null) {
        try {
            const window = app.windows.byId(Number(argv[1]));
            const tab = window.tabs[Number(argv[2])];
            const session = tab.currentSession();
            if (session.id() === argv[0]) {
                window.select();
                tab.select();
                session.select();
                app.activate();
                return session.tty();
            }
        } catch (_) { /* A tab may have moved. Resolve its stable ID below. */ }
    }
    const windows = app.windows();
    const tabs = [];
    for (let w = 0; w < windows.length; w++) {
        const window = windows[w];
        const entries = window.tabs();
        for (let t = 0; t < entries.length; t++) {
            const tab = entries[t];
            // Use the active session for the picker. For an existing pin, search
            // all sessions so moving or splitting a tab preserves its identity.
            const sessions = argv.length ? tab.sessions() : [tab.currentSession()];
            for (const session of sessions) {
                const id = session.id();
                if (argv.length) {
                    if (id !== argv[0]) continue;
                    window.select();
                    tab.select();
                    session.select();
                    app.activate();
                    return session.tty();
                }
                tabs.push({id, tty: session.tty(), name: session.name(),
                           windowId: window.id(), tabIndex: t,
                           location: "Window " + (w + 1) + " · Tab " + (t + 1)});
            }
        }
    }
    if (argv.length) throw Error("That iTerm tab has closed. Choose a new tab in Setup.");
    return JSON.stringify(tabs);
}

function run(argv) {
    if (argv[0] !== "serve") return accessTab(argv);
    ObjC.import("Foundation");
    const input = $.NSFileHandle.fileHandleWithStandardInput;
    const output = $.NSFileHandle.fileHandleWithStandardOutput;
    let pending = "";
    while (true) {
        const chunk = input.availableData;
        if (chunk.length === 0) return;
        pending += ObjC.unwrap($.NSString.alloc.initWithDataEncoding(chunk, $.NSUTF8StringEncoding));
        let end;
        while ((end = pending.indexOf("\n")) >= 0) {
            let result;
            try {
                result = {tty: accessTab(JSON.parse(pending.slice(0, end)))};
            } catch (error) {
                result = {error: error.message};
            }
            pending = pending.slice(end + 1);
            const line = $(JSON.stringify(result) + "\n").dataUsingEncoding($.NSUTF8StringEncoding);
            output.writeData(line);
        }
    }
}
