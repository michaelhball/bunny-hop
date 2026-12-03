#!/usr/bin/env python3
"""Local Mac bridge for the Bunny Hop Android remote."""
import argparse
import hmac
import json
import os
import re
import secrets
import subprocess
from threading import Lock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 47831
TARGET = re.compile(r"\$\d+:@\d+")
APPS = {"slack": "Slack"}
CLIENT_FORMAT = "#{client_tty}\t#{session_id}:#{window_id}"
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

    def clients(self):
        rows = run("tmux", "list-clients", "-F", CLIENT_FORMAT).splitlines()
        return dict(row.split("\t", 1) for row in rows if "\t" in row)

    def choose_client(self, clients):
        if self.client in clients:
            return self.client
        if not self.client and len(clients) == 1:
            return next(iter(clients))
        if not clients:
            raise ValueError("Attach a tmux client on the Mac.")
        raise ValueError("Select the terminal with --client TTY on the Mac.")

    def state(self):
        windows = []
        notice = ""
        try:
            # tmux executes both queries with a single connection to its server.
            rows = run("tmux", "list-clients", "-F", "client\t" + CLIENT_FORMAT, ";",
                       "list-windows", "-a", "-F", "window\t" + WINDOW_FORMAT).splitlines()
            clients = {}
            for row in rows:
                if row.startswith("client\t"):
                    _, tty, target = row.split("\t", 2)
                    clients[tty] = target
            client = self.choose_client(clients)
            for row in rows:
                if not row.startswith("window\t"):
                    continue
                line = row[len("window\t"):]
                fields = line.split("\t")
                if len(fields) != 5:
                    continue
                target, session, window, name, command = fields
                windows.append(dict(target=target, name=name, detail=f"{session}  ·  window {window}  ·  {command}",
                                  active=target == clients[client]))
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

    def action(self, path):
        if path == "/mic":
            run("open", "-g", "superwhisper://record")
        elif path.startswith("/app/"):
            self.activate(path[5:])
        elif path.startswith("/window/") and TARGET.fullmatch(path[8:]):
            client = self.choose_client(self.clients())
            run("tmux", "switch-client", "-c", client, "-t", path[8:])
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

    def handle_api(self, post):
        # Only empty requests are supported. Close on unexpected bodies so bytes
        # from one request cannot be interpreted as the next persistent request.
        if self.headers.get("Transfer-Encoding") or self.headers.get("Content-Length", "0") != "0":
            self.close_connection = True
            return self.reply(400, {"error": "Expected an empty request"})
        if not hmac.compare_digest(self.headers.get("Authorization", "").encode(),
                                   self.server.authorization):
            return self.reply(401, {"error": "Check the pairing code shown on the Mac."})
        try:
            if post:
                with self.server.deck.action_lock:
                    self.server.deck.action(self.path)
                self.reply(200, {})
            elif self.path == "/state":
                self.reply(200, self.server.deck.state())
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
