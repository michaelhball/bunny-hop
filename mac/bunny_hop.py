#!/usr/bin/env python3
"""Local Mac bridge for the Bunny Hop Android remote."""
import hmac
import json
import re
import subprocess
import unicodedata
from pathlib import Path
from threading import Lock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import NamedTuple

if __package__:
    from . import claude_activity, conversations
    from .iterm_focus import ItermFocus, ScriptWorker
else:
    import claude_activity, conversations
    from iterm_focus import ItermFocus, ScriptWorker

TARGET = re.compile(r"\$[0-9]+:@[0-9]+")
RENAME = re.compile(r"/window/(" + TARGET.pattern + r")/rename")
TMUX_SERVER = "#{pid}-#{start_time}"
INSTANCE = re.compile(r"[0-9]+-[0-9]+")
PINNED_WINDOW = re.compile(r"/tmux/(" + INSTANCE.pattern + ")/(" + TARGET.pattern + ")")
PINNED_RENAME = re.compile(PINNED_WINDOW.pattern + "/rename")
ITERM_SCRIPT = str(Path(__file__).with_name("iterm.js"))
SESSION_ID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
APPS = {"slack": "com.tinyspeck.slackmacgap", "codex": "com.openai.codex"}
CLIENT_FORMAT = "#{client_tty}\t#{session_id}:#{window_id}\t#{client_pid}/#{client_created}"
WINDOW_FORMAT = "#{session_id}:#{window_id}\t#{session_name}\t#{window_index}\t#{window_name}\t#{pane_current_command}"
PANE_TERMINALS = "#{P:#{pane_id}=#{pane_tty} }"


def run(*args):
    try:
        proc = subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=4)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError(str(exc)) from exc
    if proc.returncode:
        raise ValueError(proc.stderr.strip() or "Command failed")
    return proc.stdout.rstrip("\n")


class ChooseTmuxClient(ValueError):
    pass


class TmuxClient(NamedTuple):
    target: str
    identity: str
    session_name: str = ""


class Deck:
    def __init__(self, client, terminal, browser):
        self.client = client
        self.terminal = terminal
        self.browser = browser
        self.action_lock = Lock()
        self.tabs = None
        self.focus = ItermFocus(ITERM_SCRIPT)
        self.mac_apps = ScriptWorker(Path(__file__).with_name("mac_apps.js"))
        self.claude = claude_activity.ClaudeActivity()

    def clients(self, expected_server=None, *, include_session_name=False):
        fmt = CLIENT_FORMAT + ("\t#{client_session}" if include_session_name else "")
        args = ["list-clients", "-F", fmt]
        if expected_server:
            args = ["display-message", "-p", TMUX_SERVER, ";", *args]
        # tmux separates records with LF. Other Unicode line separators may be
        # part of a name and must not break its association with the client tty.
        rows = run("tmux", *args).split("\n")
        if expected_server and (not rows or rows.pop(0) != expected_server):
            raise ValueError("This tmux server restarted. Pin the window again.")
        return self.parse_clients(rows)

    @staticmethod
    def parse_clients(rows):
        clients = {}
        for row in rows:
            if row:
                tty, target, identity, *session_name = row.split("\t", 3)
                clients[tty] = TmuxClient(target, identity, *session_name)
        return clients

    def choose_client(self, clients):
        if self.client in clients:
            return self.client
        if not self.client and len(clients) == 1:
            return next(iter(clients))
        if not clients:
            raise ValueError("Attach a tmux client on the Mac.")
        raise ChooseTmuxClient("Multiple tmux clients are attached.")

    def discover_tabs(self):
        rows = json.loads(run("osascript", "-l", "JavaScript", ITERM_SCRIPT))
        try:
            clients = self.clients(include_session_name=True)
        except ValueError:
            clients = {}
        items = []
        for tab in rows:
            client = clients.get(tab["tty"])
            tab["client"] = client.identity if client else None
            item = {"id": tab["id"], "name": tab["name"], "location": tab["location"], "tmux": client is not None}
            if client and client.session_name:
                item["sessionName"] = client.session_name
            items.append(item)
        self.tabs = {tab["id"]: tab for tab in rows}
        return {"tabs": items}

    def source_tab(self, source, clients):
        if self.tabs is None:
            self.discover_tabs()
        tab = self.tabs.get(source)
        client = clients.get(tab["tty"]) if tab else None
        if client is None or client.identity != tab["client"]:
            raise ChooseTmuxClient("The chosen tmux client is no longer attached.")
        return tab

    def iterm_source(self, tty, identity):
        def match():
            return next((tab["id"] for tab in (self.tabs or {}).values()
                         if tab["tty"] == tty and tab["client"] == identity), None)

        source = match()
        if not source:
            self.discover_tabs()
            source = match()
        if not source:
            raise ValueError("No matching iTerm tab. Choose the tab running tmux in Setup.")
        return source

    def focus_tab(self, source):
        if not SESSION_ID.fullmatch(source):
            raise ValueError("Invalid iTerm session")
        tab = (self.tabs or {}).get(source)
        return self.focus.select(source, tab or {})

    def state(self, source=None):
        windows = []
        notice = ""
        try:
            # tmux executes both queries with a single connection to its server.
            rows = run("tmux", "list-clients", "-F", "client\t" + CLIENT_FORMAT, ";",
                       "list-windows", "-a", "-F", "\t".join(("window", WINDOW_FORMAT, TMUX_SERVER,
                                                                PANE_TERMINALS))).split("\n")
            clients = self.parse_clients(row[7:] for row in rows if row.startswith("client\t"))
            client = self.source_tab(source, clients)["tty"] if source else self.choose_client(clients)
            active = clients[client].target
            session_prefix = active.split(":", 1)[0] + ":"
            terminals = {}
            window_panes = {}
            for row in rows:
                if not row.startswith("window\t"):
                    continue
                line = row[len("window\t"):]
                fields = line.split("\t")
                if len(fields) != 7:
                    continue
                target, session, window, name, command, instance, pane_list = fields
                if source and not target.startswith(session_prefix):
                    continue
                item = dict(target=target, name=name.replace("\\\\", "\\"), detail=f"{session}  ·  window {window}  ·  {command}",
                            active=target == active)
                if INSTANCE.fullmatch(instance):
                    item["pinRoute"] = f"/tmux/{instance}/{target}"
                    window_panes[target] = []
                    for entry in pane_list.split():
                        pane, _, tty = entry.partition("=")
                        if pane.startswith("%") and tty.startswith("/dev/"):
                            identity = (instance, pane)
                            terminals[tty] = identity
                            window_panes[target].append(identity)
                windows.append(item)
            activity = self.claude.snapshot(terminals)
            for item in windows:
                status = claude_activity.most_urgent(activity.get(pane) for pane in window_panes.get(item["target"], ()))
                if status:
                    item["claudeStatus"] = status
        except ChooseTmuxClient as exc:
            return {"windows": [], "notice": str(exc), "needsTmuxClient": True}
        except ValueError as exc:
            notice = str(exc)
        return {"windows": windows, "notice": notice}

    def activate(self, key):
        if key in APPS:
            self.mac_target("/apps/" + APPS[key])
            return
        if key == "browser" and not self.browser:
            script = """ObjC.import('AppKit');
            var url = $.NSURL.URLWithString('https://example.com');
            ObjC.unwrap($.NSBundle.bundleWithURL($.NSWorkspace.sharedWorkspace.URLForApplicationToOpenURL(url)).bundleIdentifier)"""
            bundle = run("osascript", "-l", "JavaScript", "-e", script)
            return self.mac_target("/apps/" + bundle)
        name = {"terminal": self.terminal, "browser": self.browser}.get(key)
        if not name:
            raise ValueError("Unknown application")
        self.mac_apps.call({"op": "focus", "name": name})

    def mac_target(self, path, listing=False):
        parts = path.split("/")
        if parts == ["", "apps"] and listing:
            return self.mac_apps.call({"op": "apps"})
        if len(parts) not in (3, 4) or parts[:2] != ["", "apps"]:
            raise ValueError("Invalid app destination")
        if not all(re.fullmatch(r"[a-zA-Z0-9._-]{1,255}", key) for key in parts[2:]):
            raise ValueError("Invalid app destination")
        if listing and len(parts) != 3:
            raise ValueError("Invalid window list")
        return self.mac_apps.call({"op": "windows" if listing else "focus", "app": parts[2],
                                   "window": parts[3] if len(parts) == 4 else None},
                                  timeout=45 if listing else 4)

    def window_client(self, target, source, expected_server=None):
        clients = self.clients(expected_server)
        if source:
            client = self.source_tab(source, clients)["tty"]
            if clients[client].target.partition(":")[0] != target.partition(":")[0]:
                raise ValueError("The tmux session changed. Refresh and try again.")
        else:
            client = self.choose_client(clients)
        return client, clients[client].identity

    def rename_window(self, target, name, source=None, expected_server=None):
        if (not TARGET.fullmatch(target) or not isinstance(name, str) or not name.strip()
                or len(name) > 128 or any(unicodedata.category(c) in {"Cc", "Cs", "Zl", "Zp"} for c in name)):
            raise ValueError("Use a single-line window name of 1–128 characters.")
        self.window_client(target, source, expected_server)
        # rename-window expands tmux formats. Its command parser also treats a
        # final semicolon as a separator, even when passed in a separate argv.
        literal = name.replace("#", "##")
        if literal.endswith(";"):
            literal = literal[:-1] + r"\;"
        actual = run("tmux", "rename-window", "-t", target, "--", literal, ";",
                     "display-message", "-p", "-t", target, "#{window_name}").replace("\\\\", "\\")
        if actual != name:
            raise ValueError("tmux did not keep that name. Try again.")
        return actual

    def action(self, path, source=None):
        pinned = PINNED_WINDOW.fullmatch(path)
        if pinned:
            path = "/window/" + pinned[2]
        if path == "/mic":
            run("open", "-g", "superwhisper://record")
        elif path.startswith("/chat/"):
            parts = path.split("/")
            if len(parts) != 4 or parts[2] not in conversations.ROUTES or not SESSION_ID.fullmatch(parts[3]):
                raise ValueError("Invalid conversation")
            bundle, prefix = conversations.ROUTES[parts[2]]
            self.mac_apps.call({"op": "chat", "app": bundle, "url": prefix + parts[3]})
        elif path.startswith("/tab/"):
            self.focus_tab(path[5:])
        elif path.startswith("/apps/"):
            self.mac_target(path)
        elif path.startswith("/app/"):
            self.activate(path[5:])
        elif path.startswith("/window/") and TARGET.fullmatch(path[8:]):
            target = path[8:]
            client, identity = self.window_client(target, source, pinned[1] if pinned else None)
            if not source and self.terminal.lower() in {"iterm", "iterm2", "iterm.app", "iterm2.app"}:
                source = self.iterm_source(client, identity)
            if source and self.focus_tab(source) != client:
                raise ValueError("The chosen terminal changed. Open Setup.")
            run("tmux", "switch-client", "-c", client, "-t", target)
            if not source:
                self.activate("terminal")
        else:
            raise ValueError("Unknown action")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True
    timeout = 15

    def log_message(self, *args):
        pass

    def reply(self, status, value):
        data = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def authorized(self):
        return hmac.compare_digest(self.headers.get("Authorization", "").encode(),
                                   self.server.authorization)

    def handle_api(self, post):
        if not self.authorized():
            self.close_connection = True
            return self.reply(401, {"error": "Check the pairing code shown on the Mac."})
        pinned = PINNED_RENAME.fullmatch(self.path) if post else None
        rename = pinned or (RENAME.fullmatch(self.path) if post else None)
        lengths = self.headers.get_all("Content-Length", [])
        length = lengths[0] if lengths else "0"
        if ("Transfer-Encoding" in self.headers or len(lengths) > 1 or not re.fullmatch(r"[0-9]{1,4}", length)
                or (rename and not 0 < int(length) <= 2048) or (not rename and length != "0")):
            self.close_connection = True
            return self.reply(400, {"error": "Invalid request length"})
        try:
            if rename:
                body = self.rfile.read(int(length))
                if len(body) != int(length):
                    self.close_connection = True
                    raise ValueError("Incomplete window name")
                if self.headers.get_content_type() != "application/json":
                    raise ValueError("Expected a JSON window name")
                try:
                    data = json.loads(body.decode("utf-8"))
                except (ValueError, RecursionError):
                    raise ValueError("Invalid window name") from None
                if not isinstance(data, dict) or set(data) != {"name"}:
                    raise ValueError("Expected a window name")
            source = self.headers.get("X-Bunny-Hop-Source")
            if source and not SESSION_ID.fullmatch(source):
                raise ValueError("Invalid tmux source")
            if post:
                response = {}
                with self.server.deck.action_lock:
                    if pinned:
                        response["name"] = self.server.deck.rename_window(pinned[2], data["name"], source, pinned[1])
                    elif rename:
                        response["name"] = self.server.deck.rename_window(rename[1], data["name"], source)
                    else:
                        self.server.deck.action(self.path, source)
                self.reply(200, response)
            elif self.path == "/state":
                self.reply(200, self.server.deck.state(source))
            elif self.path == "/apps" or self.path.startswith("/apps/"):
                self.reply(200, self.server.deck.mac_target(self.path, listing=True))
            elif (icon := re.fullmatch(r"/icons/([a-zA-Z0-9._-]{1,255})", self.path)):
                self.reply(200, self.server.deck.mac_apps.call({"op": "icon", "app": icon[1]}))
            elif self.path == "/chats/codex":
                self.reply(200, {"items": conversations.recent_codex()})
            elif self.path == "/chats/clipboard":
                self.reply(200, conversations.chat_target(run("pbpaste")))
            elif self.path == "/tabs":
                self.reply(200, self.server.deck.discover_tabs())
            else:
                self.reply(404, {"error": "Unknown route"})
        except ValueError as exc:
            self.reply(400, {"error": str(exc)})

    def do_GET(self):
        self.handle_api(False)

    def do_POST(self):
        self.handle_api(True)


if __name__ == "__main__":
    raise SystemExit("Open the bunny hop Mac companion to pair with your phone.")
