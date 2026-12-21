import json
import logging
import math
from copy import deepcopy
from pathlib import Path
from threading import RLock

from config import DEFAULT_SETTINGS, SETTINGS_PATH
from storage.file_manager import FileManager


logger = logging.getLogger(__name__)


class SettingsManager:
    def __init__(self, path: str | Path, definitions: dict):
        self._path = Path(path)
        self._definitions = deepcopy(definitions)
        self._lock = RLock()
        self._defaults = {
            name: self._validate(name, definition["default"])
            for name, definition in self._definitions.items()
        }
        self._overrides = {}
        self._loaded = False

    def _validate(self, name: str, value):
        if name not in self._definitions:
            raise ValueError(f"Unknown setting: {name}")

        definition = self._definitions[name]
        expected = definition["type"]

        # JSON scalar types only. bool must not be accepted as int/float.
        if expected is float:
            if type(value) not in (int, float):
                raise TypeError(f"{name} must be a number")
            value = float(value)
            if not math.isfinite(value):
                raise ValueError(f"{name} must be finite")
        elif expected in (bool, int, str):
            if type(value) is not expected:
                raise TypeError(f"{name} must be {expected.__name__}")
        else:
            raise TypeError(f"Unsupported setting type: {expected}")

        if "minimum" in definition and value < definition["minimum"]:
            raise ValueError(f"{name} must be >= {definition['minimum']}")
        if "maximum" in definition and value > definition["maximum"]:
            raise ValueError(f"{name} must be <= {definition['maximum']}")
        if "choices" in definition and value not in definition["choices"]:
            raise ValueError(f"{name} must be one of {definition['choices']}")

        return value

    def load(self) -> bool:
        """Load overrides. Missing/blank files mean defaults; invalid entries are skipped."""
        with self._lock:
            try:
                try:
                    data = FileManager.load_json(self._path)
                except FileNotFoundError:
                    data = {}
                except json.JSONDecodeError as exc:
                    if exc.doc.strip():
                        raise
                    data = {}

                if not isinstance(data, dict):
                    raise ValueError("Settings file must contain a JSON object")
            except (OSError, ValueError) as exc:
                logger.error("Could not load settings: %s", exc)
                # Protect unreadable/corrupt files against accidental overwrite.
                self._loaded = False
                return False

            overrides = {}
            for name, value in data.items():
                try:
                    value = self._validate(name, value)
                except (TypeError, ValueError, OverflowError) as exc:
                    logger.warning("Ignoring setting %s: %s", name, exc)
                    continue
                if value != self._defaults[name]:
                    overrides[name] = value

            self._overrides = overrides
            self._loaded = True
            logger.info("Loaded %s settings overrides", len(overrides))
            return True

    def get(self, name: str):
        with self._lock:
            if name not in self._defaults:
                raise KeyError(f"Unknown setting: {name}")
            return self._overrides.get(name, self._defaults[name])

    def get_all(self) -> dict:
        with self._lock:
            return {**self._defaults, **self._overrides}

    def get_definitions(self) -> dict:
        with self._lock:
            return deepcopy(self._definitions)

    def get_overrides(self) -> dict:
        with self._lock:
            return self._overrides.copy()

    def _commit(self, overrides: dict) -> bool:
        # Caller holds the lock. Save before changing the active values.
        if not self._loaded:
            logger.error("Settings must be successfully loaded before editing")
            return False
        try:
            FileManager.save_json(self._path, overrides)
        except (OSError, ValueError, TypeError) as exc:
            logger.error("Could not save settings: %s", exc)
            return False
        self._overrides = overrides
        return True

    def prepare(self, changes, expected=None, *, save=False, check=None):
        """Validate one draft and optionally persist the batch once."""
        with self._lock:
            current = self.get_all()
            if expected is not None and expected != current:
                raise ValueError("Settings changed on the Pi. Reload before editing.")
            candidate = {**current, **{k: self._validate(k, v) for k, v in changes.items()}}
            if check:
                check(candidate)
            if save and current != candidate:
                overrides = {k: v for k, v in candidate.items() if v != self._defaults[k]}
                if not self._commit(overrides):
                    raise OSError("Settings could not be saved")
            return candidate

    def set(self, name: str, value) -> bool:
        with self._lock:
            try:
                value = self._validate(name, value)
            except (TypeError, ValueError, OverflowError) as exc:
                logger.error("Invalid setting: %s", exc)
                return False

            overrides = self._overrides.copy()
            if value == self._defaults[name]:
                overrides.pop(name, None)
            else:
                overrides[name] = value
            return self._commit(overrides)

    def reset(self, name: str) -> bool:
        with self._lock:
            if name not in self._defaults:
                logger.error("Unknown setting: %s", name)
                return False
            overrides = self._overrides.copy()
            overrides.pop(name, None)
            return self._commit(overrides)

    def reset_all(self) -> bool:
        with self._lock:
            return self._commit({})


# Explicitly call settings.load() in main(), before initializing managers.
settings = SettingsManager(SETTINGS_PATH, DEFAULT_SETTINGS)
