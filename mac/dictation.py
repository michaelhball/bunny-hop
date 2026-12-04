"""One phone-owned Superwhisper recording. Only explicit completion can request Send."""
from collections import deque
from threading import RLock, Timer
import time


class Dictation:
    def __init__(self, record, shortcut, *, lease=12, clock=time.monotonic):
        self.record = record
        self.shortcut = shortcut
        self.lease = lease
        self.clock = clock
        self.lock = RLock()
        self.owner = None
        self.send_enabled = False
        self.deadline = 0
        self.timer = None
        self.finished = deque(maxlen=128)

    def _arm(self, token, delay):
        self.timer = Timer(delay, self._expire, (token,))
        self.timer.daemon = True
        self.timer.start()

    def _expire(self, token):
        with self.lock:
            if token != self.owner:
                return
            remaining = self.deadline - self.clock()
            if remaining > 0:
                self._arm(token, remaining)
            else:
                self.close()

    def _forget(self):
        self.finished.append(self.owner)
        self.owner = None
        self.send_enabled = False
        if self.timer:
            self.timer.cancel()
            self.timer = None

    def close(self):
        with self.lock:
            if self.owner:
                self._forget()
                self.record("stop")

    def command(self, token, verb):
        with self.lock:
            if verb in ("start", "start-send"):
                if token == self.owner:
                    return
                if token in self.finished:
                    raise ValueError("This dictation has ended. Start a new recording.")
                if self.owner:
                    raise ValueError("A recording is already in progress.")
                if verb == "start-send":
                    self.shortcut("prepareSend")
                self.record("start")
                self.owner = token
                self.send_enabled = verb == "start-send"
                self.deadline = self.clock() + self.lease
                self._arm(token, self.lease)
                return
            if token != self.owner:
                if verb == "stop":
                    self.finished.append(token)  # A cancellation may overtake an in-flight start.
                    return
                if verb == "finish" and token in self.finished:
                    return
                raise ValueError("This recording is no longer active.")
            if verb == "keep":
                self.deadline = self.clock() + self.lease
                return
            wants_send = verb == "finish" and self.send_enabled
            self._forget()  # A retry cannot submit the text twice.
            if wants_send:
                try:
                    self.shortcut("dictationSend")
                    return
                except ValueError:
                    self.record("stop")
                    raise
            self.record("stop")
