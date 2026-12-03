#!/usr/bin/env python3
"""Local Mac bridge for the Bunny Hop Android remote."""
import argparse
import hmac
import json
import os
import re
import secrets
import subprocess
from pathlib import Path
from threading import Lock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

if __package__:
    from . import conversations
    from .iterm_focus import ItermFocus, ScriptWorker
else:
    import conversations
    from iterm_focus import ItermFocus, ScriptWorker

PORT = 47831
TARGET = re.compile(r"\$\d+:@\d+")
ITERM_SCRIPT = str(Path(__file__).with_name("iterm.js"))
SESSION_ID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
APPS = {"slack": "Slack"}
CLIENT_FORMAT = "#{client_tty}\t#{session_id}:#{window_id}\t#{client_pid}/#{client_created}"
WINDOW_FORMAT = "#{session_id}:#{window_id}\t#{session_name}\t#{window_index}\t#{window_name}\t#{pane_current_command}"


def run(*args):
    try:
        proc = subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=4)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError(str(exc)) from exc
    if proc.returncode:
        raise ValueError(proc.stderr.strip() or "Command failed")
    return proc.stdout.rstrip("\n")


class Deck:
    def __init__(self, client, terminal, browser):
        self.client = client
        self.terminal = terminal
        self.browser = browser
        self.action_lock = Lock()
        self.tabs = None
        self.focus = ItermFocus(ITERM_SCRIPT)
        self.mac_apps = ScriptWorker(Path(__file__).with_name("mac_apps.js"))

    def clients(self):
        rows = run("tmux", "list-clients", "-F", CLIENT_FORMAT).splitlines()
        return self.parse_clients(rows)

    @staticmethod
    def parse_clients(rows):
        clients = {}
        for row in rows:
            tty, target, identity = row.split("\t")
            clients[tty] = (target, identity)
        return clients

    def choose_client(self, clients):
        if self.client in clients:
            return self.client
        if not self.client and len(clients) == 1:
            return next(iter(clients))
        if not clients:
            raise ValueError("Attach a tmux client on the Mac.")
        raise ValueError("Choose the tmux tab in Setup, or start the bridge with --client TTY.")

    def discover_tabs(self):
        rows = json.loads(run("osascript", "-l", "JavaScript", ITERM_SCRIPT))
        try:
            clients = self.clients()
        except ValueError:
            clients = {}
        for tab in rows:
            client = clients.get(tab["tty"])
            tab["client"] = client[1] if client else None
        self.tabs = {tab["id"]: tab for tab in rows}
        return {"tabs": [{"id": tab["id"], "name": tab["name"], "location": tab["location"],
                          "tmux": tab["client"] is not None} for tab in rows]}

    def source_tab(self, source, clients):
        if self.tabs is None:
            self.discover_tabs()
        tab = self.tabs.get(source)
        if not tab or not tab["client"] or clients.get(tab["tty"], (None, None))[1] != tab["client"]:
            raise ValueError("Choose the tmux tab again in Setup.")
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
                       "list-windows", "-a", "-F", "window\t" + WINDOW_FORMAT).splitlines()
            clients = self.parse_clients(row[7:] for row in rows if row.startswith("client\t"))
            client = self.source_tab(source, clients)["tty"] if source else self.choose_client(clients)
            active = clients[client][0]
            session_prefix = active.split(":", 1)[0] + ":"
            for row in rows:
                if not row.startswith("window\t"):
                    continue
                line = row[len("window\t"):]
                fields = line.split("\t")
                if len(fields) != 5:
                    continue
                target, session, window, name, command = fields
                if source and not target.startswith(session_prefix):
                    continue
                windows.append(dict(target=target, name=name, detail=f"{session}  ·  window {window}  ·  {command}",
                                  active=target == active))
        except ValueError as exc:
            notice = str(exc)
        return {"windows": windows, "notice": notice}

    def activate(self, key):
        if key == "codex":
            run("open", "-b", "com.openai.codex")
            return
        if key == "browser" and not self.browser:
            script = """ObjC.import('AppKit');
            var url = $.NSURL.URLWithString('https://example.com');
            ObjC.unwrap($.NSWorkspace.sharedWorkspace.URLForApplicationToOpenURL(url).path)"""
            name = run("osascript", "-l", "JavaScript", "-e", script)
        else:
            name = dict(APPS, terminal=self.terminal, browser=self.browser).get(key)
        if not name:
            raise ValueError("Unknown application")
        run("open", "-a", name)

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

    def action(self, path, source=None):
        if path == "/mic":
            run("open", "-g", "superwhisper://record")
        elif path.startswith("/chat/"):
            parts = path.split("/")
            if len(parts) != 4 or parts[2] not in conversations.ROUTES or not SESSION_ID.fullmatch(parts[3]):
                raise ValueError("Invalid conversation")
            bundle, prefix = conversations.ROUTES[parts[2]]
            run("open", "-b", bundle, prefix + parts[3])
        elif path.startswith("/tab/"):
            self.focus_tab(path[5:])
        elif path.startswith("/apps/"):
            self.mac_target(path)
        elif path.startswith("/app/"):
            self.activate(path[5:])
        elif path.startswith("/window/") and TARGET.fullmatch(path[8:]):
            clients = self.clients()
            target = path[8:]
            if source:
                tab = self.source_tab(source, clients)
                client = tab["tty"]
                if clients[client][0].split(":")[0] != target.split(":")[0]:
                    raise ValueError("The tmux session changed. Refresh and try again.")
            else:
                client = self.choose_client(clients)
                if self.terminal.lower() in {"iterm", "iterm2", "iterm.app", "iterm2.app"}:
                    source = self.iterm_source(client, clients[client][1])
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
        # Only empty requests are supported. Close on unexpected bodies so bytes
        # from one request cannot be interpreted as the next persistent request.
        if self.headers.get("Transfer-Encoding") or self.headers.get("Content-Length", "0") != "0":
            self.close_connection = True
            return self.reply(400, {"error": "Expected an empty request"})
        if not self.authorized():
            return self.reply(401, {"error": "Check the pairing code shown on the Mac."})
        try:
            source = self.headers.get("X-Bunny-Hop-Source")
            if source and not SESSION_ID.fullmatch(source):
                raise ValueError("Invalid tmux source")
            if post:
                with self.server.deck.action_lock:
                    self.server.deck.action(self.path, source)
                self.reply(200, {})
            elif self.path == "/state":
                self.reply(200, self.server.deck.state(source))
            elif self.path == "/apps" or self.path.startswith("/apps/"):
                self.reply(200, self.server.deck.mac_target(self.path, listing=True))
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
    terminals = {"iTerm.app": "iTerm", "WezTerm": "WezTerm", "ghostty": "Ghostty",
                 "vscode": "Visual Studio Code", "WarpTerminal": "Warp"}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client", help="tmux client TTY (required with multiple attached clients)")
    parser.add_argument("--terminal", default=terminals.get(os.getenv("TERM_PROGRAM"), "Terminal"))
    parser.add_argument("--browser", help="browser application name (default: macOS default browser)")
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", PORT), Handler) as server:
        server.deck = Deck(args.client, args.terminal, args.browser)
        code = secrets.token_hex(6)
        server.authorization = ("Bearer " + code).encode()
        print(f"Bunny Hop pairing code: {code}\nTerminal: {args.terminal}\nListening on localhost:{PORT}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.deck.focus.close()
            server.deck.mac_apps.close()
