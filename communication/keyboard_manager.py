from communication.console_io import input, print
import threading
import shlex
import readline

from communication.value_parser import parse_argument
from communication.settings_menu import SettingsMenu
from communication.logging_control import loglevel
from collections import defaultdict
from inspect import Parameter
from communication.rule_menu import RuleMenu
from media.media_context import MediaContext
from events import events


class KeyboardManager:

    def __init__(self):
        
        self._stop_event = threading.Event()
        self._rule_menu = RuleMenu()
        self._settings_menu = SettingsMenu()

        self._commands = {
            "help": (self._show_help, "Display available commands"),
            "exit": (self.close, "Exit this console"),
            "rules": (self._rule_menu.run, "Open rule manager"),
            "settings": (self._settings_menu.run, "Open settings manager"),
            "loglevel": (loglevel, "Get or change logging level"),
        }


    # ---------------------
    # LIFECYCLE
    # ---------------------

    def run(self):

        # Prevent registered actions from conflicting
        # with native keyboard commands.
        for action in events.get_actions():
            if action.name in self._commands:
                raise ValueError(
                    f"Action conflicts with keyboard command: {action.name}"
                )

        self._stop_event.clear()

        print("Keyboard Manager started. Type 'help'.")

        try:
            self._listen()
        finally:
            self.close()

    def close(self):
        self._stop_event.set()

    # ---------------------
    # INPUT HANDLING
    # ---------------------

    def _listen(self):

        while not self._stop_event.is_set():

            try:
                line = input("> ").strip()

            except (EOFError, OSError):
                break

            try:
                self._process_command(line)

            except Exception as e:
                print(f"Command error: {e}")

    def _process_command(self, command):

        parts = shlex.split(command)

        if not parts:
            return

        name = parts[0]
        args = parts[1:]

        # Native keyboard commands
        if name in self._commands:
            callback, _ = self._commands[name]
            return callback(*args)

        # Automatically discovered actions
        try:
            action = events.get_action(name)
        except ValueError:
            action = None

        if action is not None:
            return self._execute_action(action, args)

        print(f"Unknown command: {name}")

    # ---------------------
    # ACTION EXECUTION
    # ---------------------

    def _execute_action(self, action, args):

        result = run_action(action, args)

        if result is False:
            print(f"Action rejected: {action.name}")

        elif result is not None and result is not True:
            print(result)

        return result

    # ---------------------
    # HELP
    # ---------------------

    def _show_help(self):

        print("\n" + "=" * 60)
        print("                    COMMAND REFERENCE")
        print("=" * 60)

        print("\n[ GENERAL ]\n")

        for name, (_, description) in self._commands.items():
            print(f"  {name:<25} {description}")

        actions = events.get_actions()
        groups = defaultdict(list)

        # Group actions by name prefix
        for action in actions:
            prefix, separator, _ = action.name.partition("_")
            group = prefix if separator else "other"

            groups[group].append(action)

        # Display registered actions
        for group in sorted(groups):

            print(f"\n[ {group.upper()} ]\n")

            for action in sorted(groups[group], key=lambda a: a.name):

                arguments = []

                for parameter in action.parameters:

                    if parameter.default is Parameter.empty:
                        arguments.append(
                            f"<{parameter.name}>"
                        )
                    else:
                        arguments.append(
                            f"[{parameter.name}={parameter.default}]"
                        )

                usage = " ".join([
                    action.name,
                    *arguments
                ])

                print(f"  {usage}")

                if action.description:
                    print(f"    {action.description}")

                print()

        print("\n" + "=" * 60 + "\n")



def run_action(action, args):
    parameters = action.parameters

    if len(args) > len(parameters):
        raise ValueError(
            f"Too many arguments for {action.name}"
        )

    arguments = {
        parameter.name: parse_argument(
            value, parameter
        )
        for value, parameter in zip(args, parameters)
    }

    return events.execute_action(
        action.name,
        **arguments
    )


