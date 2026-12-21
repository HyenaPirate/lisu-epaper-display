"""Console editor for configurable settings."""
from communication.console_io import input, print

from collections import defaultdict

from communication.value_parser import parse_value
from settings import settings


class SettingsMenu:
    def __init__(self, manager=settings):
        self._settings = manager

    @staticmethod
    def _choose(title, labels):
        print(f"\n=== {title} ===")
        for number, label in enumerate(labels, 1):
            print(f"{number}. {label}")
        print("0. Back")
        while True:
            raw = input("Select: ").strip()
            if raw in ("0", ":back"):
                return None
            try:
                number = int(raw)
                if 1 <= number <= len(labels):
                    return number - 1
            except ValueError:
                pass
            print("Select a listed number.")

    @staticmethod
    def _confirm(prompt):
        while True:
            value = input(f"{prompt} [y/N]: ").strip().lower()
            if value in ("", "n", "no", ":back"):
                return False
            if value in ("y", "yes"):
                return True
            print("Enter y or n.")

    @staticmethod
    def _report(success):
        if success:
            print("Saved. Some changes may require restarting the application or mode.")
        else:
            print("Change rejected. Original value retained; see the log for details.")

    @staticmethod
    def _group(name):
        prefix, separator, _ = name.partition("_")
        if not separator:
            return "Other"
        return {
            "clock": "Modes", "dashboard": "Modes", "mode": "Modes",
            "sensor": "Sensors", "led": "LEDs", "mqtt": "MQTT",
        }.get(prefix, prefix.title())

    def run(self):
        try:
            while True:
                groups = defaultdict(list)
                for name in self._settings.get_definitions():
                    groups[self._group(name)].append(name)
                categories = list(groups)
                choice = self._choose("SETTINGS", categories + ["Reset all settings"])
                if choice is None:
                    return
                if choice == len(categories):
                    if self._confirm("Restore ALL settings to their defaults?"):
                        self._report(self._settings.reset_all())
                else:
                    category = categories[choice]
                    self._category(category, groups[category])
        except EOFError:
            return

    def _category(self, category, names):
        while True:
            values = self._settings.get_all()
            overrides = self._settings.get_overrides()
            labels = [f"{name} = {values[name]!r}" +
                      (" [override]" if name in overrides else "")
                      for name in names]
            choice = self._choose(f"{category.upper()} SETTINGS", labels)
            if choice is None:
                return
            self._edit(names[choice])

    def _edit(self, name):
        definition = self._settings.get_definitions()[name]
        while True:
            print(f"\n{definition.get('description', '')}")
            print(f"Current value: {self._settings.get(name)!r}")
            print(f"Default value: {definition['default']!r}")
            print(f"Type: {definition['type'].__name__}")
            for key in ("minimum", "maximum", "choices"):
                if key in definition:
                    print(f"{key.title()}: {definition[key]}")
            choice = self._choose(name, ["Change value", "Restore default"])
            if choice is None:
                return
            if choice == 1:
                if self._confirm("Restore default?"):
                    self._report(self._settings.reset(name))
                continue
            if "choices" in definition:
                choices = list(definition["choices"])
                selected = self._choose("AVAILABLE VALUES", [repr(v) for v in choices])
                if selected is None:
                    continue
                value = choices[selected]
            else:
                raw = input("New value (:back to cancel): ")
                if raw.strip() == ":back":
                    continue
                try:
                    value = parse_value(raw, definition["type"])
                except (TypeError, ValueError, OverflowError) as exc:
                    print(f"Invalid input: {exc}")
                    continue
            self._report(self._settings.set(name, value))
