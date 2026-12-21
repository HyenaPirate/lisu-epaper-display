"""One interactive KeyboardManager per open browser terminal."""
import logging
import threading
import time
from .console_io import current

LEASE = 180
LIMIT = 24000


class Session(logging.Handler):
    def __init__(self):
        super().__init__()
        self.setFormatter(logging.Formatter("%(levelname)s %(name)s · %(message)s"))
        self.condition = threading.Condition()
        self.deadline = time.monotonic() + LEASE
        self.buffer = ""
        self.cursor = 0
        self.prompt = self.line = None
        self.turn = 0
        self.done = False
        self.thread = threading.Thread(target=self.run, name="WebKeyboard", daemon=True)
        self.timer = None
        self.watch()
        self.thread.start()

    def watch(self):
        # Also expire while KeyboardManager is waiting on a slow action.
        with self.condition:
            if self.done:
                return
            remaining = self.deadline - time.monotonic()
            if remaining > 0:
                self.timer = threading.Timer(remaining, self.watch)
                self.timer.daemon = True
                self.timer.start()
                return
        self.finish()

    def emit(self, record):
        if not record.name.startswith("paho."):
            self.write(self.format(record) + "\n")

    def write(self, text):
        with self.condition:
            if not self.done:
                self.buffer = (self.buffer + text)[-LIMIT:]
                self.cursor += len(text)

    def finish(self):
        with self.condition:
            self.done = True
            if self.timer:
                self.timer.cancel()
            self.prompt = self.line = None
            self.condition.notify_all()
        logging.getLogger().removeHandler(self)

    def run(self):
        token = current.set(self)
        try:
            from .keyboard_manager import KeyboardManager
            logging.getLogger().addHandler(self)
            if not self.done:
                KeyboardManager().run()
        except Exception as exc:
            self.write(f"Console error: {exc}\n")
        finally:
            self.finish()
            current.reset(token)

    def read(self, prompt):
        with self.condition:
            if self.done:
                raise EOFError
            self.prompt = prompt
            self.turn += 1
            self.condition.notify_all()
            while self.line is None:
                remaining = self.deadline - time.monotonic()
                if self.done or remaining <= 0:
                    raise EOFError
                self.condition.wait(remaining)
            line, self.line = self.line, None
            return line

    def exchange(self, args):
        cursor = args.get("cursor", 0)
        with self.condition:
            if type(cursor) is not int or not 0 <= cursor <= self.cursor:
                raise ValueError("Invalid console position")
            if not self.done:
                self.deadline = time.monotonic() + LEASE
            if "line" in args:
                line = args["line"]
                if not isinstance(line, str) or len(line) > 4096 or "\n" in line or "\r" in line:
                    raise ValueError("Enter one line up to 4096 characters")
                if self.done or self.prompt is None or args.get("turn") != self.turn:
                    raise ValueError("Prompt changed. Check the console.")
                self.write(self.prompt + line + "\n")
                self.prompt, self.line = None, line
                self.condition.notify_all()
            if "line" in args or args.get("action") == "open":
                self.condition.wait_for(lambda: self.prompt is not None or self.done, 0.08)
            count = self.cursor - cursor
            return dict(text=self.buffer[-count:] if count else "", skipped=count > LIMIT,
                        cursor=self.cursor, prompt=self.prompt, turn=self.turn, done=self.done)


class Consoles:
    """Called serially by the panel worker. Browser polling renews the lease."""
    def __init__(self):
        self.sessions = {}

    def handle(self, args):
        key = args.get("session")
        if not isinstance(key, str) or len(key) != 32:
            raise ValueError("Invalid console session")
        action = args.get("action")
        if action == "close":
            session = self.sessions.get(key)
            if session:
                session.finish()
            return {}
        for sid, session in list(self.sessions.items()):
            if session.deadline <= time.monotonic():
                session.finish()
            if session.done and not session.thread.is_alive() and sid != key:
                del self.sessions[sid]
        if action == "open" and key not in self.sessions:
            if len(self.sessions) >= 4:
                raise ValueError("Four consoles already open")
            self.sessions[key] = Session()
        if key not in self.sessions:
            raise ValueError("Console expired. Reopen to reconnect.")
        return self.sessions[key].exchange(args)

    def close(self):
        for session in self.sessions.values():
            session.finish()
        self.sessions.clear()
