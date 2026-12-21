"""Temporary logging verbosity control for the console."""
from communication.console_io import print

import logging


LEVELS = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
    "CRITICAL": logging.CRITICAL,
}


def set_log_level(level: str):
    """Set root level and root console handler levels, not file handler levels."""
    name = level.strip().upper()
    if name not in LEVELS:
        raise ValueError(f"Expected one of: {', '.join(LEVELS)}")
    root = logging.getLogger()
    root.setLevel(LEVELS[name])
    for handler in root.handlers:
        if isinstance(handler, logging.StreamHandler) and not isinstance(handler, logging.FileHandler):
            handler.setLevel(LEVELS[name])
    return name


def loglevel(level: str | None = None):
    if level is None:
        print(f"Current logging level: {logging.getLevelName(logging.getLogger().level)}")
        return
    name = set_log_level(level)
    print(f"Logging level changed to {name}.")
