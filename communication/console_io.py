"""Route only application console I/O. Local keyboard and other threads stay local."""
import builtins
from contextvars import ContextVar

current = ContextVar("keyboard_session", default=None)


def input(prompt=""):
    session = current.get()
    if session is None:
        return builtins.input(prompt)
    return session.read(prompt)


def print(*args, sep=" ", end="\n", **kwargs):
    session = current.get()
    if session is None:
        return builtins.print(*args, sep=sep, end=end, **kwargs)
    session.write(sep.join(map(str, args)) + end)
