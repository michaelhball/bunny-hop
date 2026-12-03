"""Foreground Claude Code activity for local tmux terminals."""
import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from threading import Lock, Thread


PRIORITY = {"idle": 1, "busy": 2, "waiting": 3}


def most_urgent(states):
    return max((state for state in states if state in PRIORITY), key=PRIORITY.get, default=None)


def terminal_activity():
    # The menu bar app does not inherit the user's interactive shell PATH.
    search_path = f"{Path.home()}/.local/bin:/opt/homebrew/bin:/usr/local/bin"
    claude = shutil.which("claude", path=search_path)
    if not claude:
        return {}
    options = dict(stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=4, text=True)
    # This is Claude Code's supported read-only session status interface. Run
    # outside the user's projects. Never forward names, paths or prompts.
    sessions = json.loads(subprocess.check_output(
        [claude, "agents", "--json"], cwd=Path.home(),
        env={**os.environ, "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"}, **options))
    if not isinstance(sessions, list):
        return {}
    states = {s["pid"]: s["status"] for s in sessions if isinstance(s, dict)
              and s.get("kind") == "interactive" and type(s.get("pid")) is int and s["pid"] > 0
              and isinstance(s.get("status"), str) and s["status"] in PRIORITY}
    if not states:
        return {}
    processes = subprocess.check_output(
        ["/bin/ps", "-p", ",".join(map(str, states)), "-o", "pid=,tty=,pgid=,tpgid=,stat="], **options)
    terminals = {}
    for row in processes.splitlines():
        fields = row.split()
        if len(fields) != 5:
            continue
        pid, tty, group, foreground, stat = fields
        if group != foreground or stat.startswith(("T", "Z")) or tty in ("??", "?"):
            continue
        terminal = "/dev/" + tty
        terminals[terminal] = most_urgent((terminals.get(terminal), states.get(int(pid))))
    return terminals


def registry_stamp():
    # Use metadata only as a cheap change hint. The periodic refresh also works
    # with a custom Claude config directory or a different registry layout.
    try:
        with os.scandir(Path.home() / ".claude" / "sessions") as files:
            return sorted((entry.name, entry.stat(follow_symlinks=False).st_mtime_ns) for entry in files
                          if entry.name.endswith(".json") and entry.name[:-5].isdigit())
    except OSError:
        return None


class ClaudeActivity:
    def __init__(self):
        self.lock = Lock()
        self.check_after = self.refresh_by = self.last_read = 0
        self.signature = None
        self.updating = False
        self.states = {}

    def snapshot(self, panes):
        """Return cached states by (tmux server, pane ID), without waiting for Claude."""
        if not panes:
            return {}
        now = time.monotonic()
        with self.lock:
            if not self.updating and now >= self.check_after:
                self.check_after = now + 1
                signature = (panes, registry_stamp())
                if signature != self.signature or now >= self.refresh_by:
                    self.signature = signature
                    self.refresh_by = now + 30
                    self.updating = True
                    Thread(target=self._refresh, args=(panes,), daemon=True).start()
            return self.states if now - self.last_read < 40 else {}

    def _refresh(self, panes):
        states = {}
        try:
            terminals = terminal_activity()
            states = {identity: terminals[tty] for tty, identity in panes.items() if terminals.get(tty)}
        except (OSError, ValueError, subprocess.SubprocessError):
            pass  # An unavailable or older Claude CLI must never interrupt hopping.
        finally:
            with self.lock:
                self.states = states
                self.last_read = time.monotonic()
                self.updating = False
