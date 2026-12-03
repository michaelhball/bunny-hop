"""Keep the macOS automation interpreter warm between tab selections."""
import json
import select
import subprocess
from threading import Lock


class ItermFocus:
    def __init__(self, script):
        self.script = script
        self.process = None
        self.lock = Lock()

    def start(self):
        if self.process is None or self.process.poll() is not None:
            self._stop()
            self.process = subprocess.Popen(
                ["osascript", "-l", "JavaScript", self.script, "serve"],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1,
            )

    def close(self):
        with self.lock:
            self._stop()

    def _stop(self):
        if self.process:
            try:
                self.process.stdin.close()
            except BrokenPipeError:
                pass
            if self.process.poll() is None:
                self.process.terminate()
            try:
                self.process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
            self.process.stdout.close()
            self.process = None

    def select(self, session, tab):
        with self.lock:
            try:
                self.start()
                self.process.stdin.write(json.dumps([session, tab.get("windowId"), tab.get("tabIndex")]) + "\n")
                self.process.stdin.flush()
                if not select.select([self.process.stdout], [], [], 4)[0]:
                    raise OSError("iTerm did not respond. Check macOS Automation permissions.")
                result = json.loads(self.process.stdout.readline())
            except (OSError, ValueError) as exc:
                self._stop()
                raise ValueError(f"Could not focus iTerm: {exc}") from exc
        if "error" in result:
            raise ValueError(result["error"])
        return result["tty"]
