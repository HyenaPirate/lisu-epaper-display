"""Interactive console editor for persisted event rules."""
from communication.console_io import input, print

import json
from enum import Enum
from inspect import Parameter
from types import UnionType
from typing import Any, Union, get_args, get_origin

from communication.value_parser import parameter_type, parse_value
from events import events
from events.condition import Condition, Operator
from events.rule import Rule, RuleAction, Trigger, _ANY_VALUE
from events.rule_validator import triggers_overlap


_USE_DEFAULT = object()


class _Cancel(Exception):
    """Cancel the current menu operation without changing the saved rule."""


class RuleMenu:
    def __init__(self, event_manager=events):
        self._events = event_manager

    def run(self):
        print("\nType :back at any prompt to cancel the current operation.")
        while True:
            try:
                choice = self._choose("RULE MANAGER", [
                    "List rules", "Create rule"
                ])
                if choice is None:
                    return
                handlers = (self._list_rules, self._create_rule)
                try:
                    handlers[choice]()
                except _Cancel:
                    print("Cancelled.")
            except (_Cancel, EOFError):
                return

    @staticmethod
    def _read(prompt):
        value = input(prompt).strip()
        if value == ":back":
            raise _Cancel()
        return value

    def _choose(self, title, labels, back="Back"):
        print(f"\n=== {title} ===")
        for index, label in enumerate(labels, 1):
            print(f"{index}. {label}")
        print(f"0. {back}")
        while True:
            raw = self._read("Select: ")
            try:
                number = int(raw)
                if 0 <= number <= len(labels):
                    return number - 1 if number else None
            except ValueError:
                pass
            print("Select a listed number.")

    def _yes(self, prompt, default=False):
        suffix = " [Y/n]: " if default else " [y/N]: "
        while True:
            raw = self._read(prompt + suffix).lower()
            if not raw:
                return default
            if raw in ("y", "yes"):
                return True
            if raw in ("n", "no"):
                return False
            print("Enter y or n.")

    def _name(self):
        while True:
            name = self._read("Rule name: ")
            if name:
                return name
            print("Rule name cannot be empty.")

    @staticmethod
    def _label(rule):
        return f"[{'Enabled' if rule.enabled else 'Disabled'}] {rule.name}"

    def _list_rules(self):
        while True:
            rules = self._events.get_rules()
            if not rules:
                print("No rules.")
                return
            index = self._choose("RULES", [self._label(rule) for rule in rules])
            if index is None:
                return
            try:
                self._rule_details(rules[index].name)
            except _Cancel:
                print("Cancelled.")

    def _rule_details(self, name):
        while True:
            rule = next((r for r in self._events.get_rules() if r.name == name), None)
            if rule is None:
                print("Rule no longer exists.")
                return
            verb = "Disable" if rule.enabled else "Enable"
            choice = self._choose(rule.name, ["View", "Modify", verb, "Delete"])
            if choice is None:
                return
            try:
                if choice == 0:
                    self._preview(rule)
                elif choice == 1:
                    # Return to the list after saving, including after a rename.
                    if self._modify_rule(rule):
                        return
                elif choice == 2:
                    if self._yes(f"{verb} '{rule.name}'?"):
                        self._report(self._events.set_rule_enabled(rule.name, not rule.enabled))
                elif choice == 3:
                    if self._yes(f"Delete '{rule.name}'?"):
                        success = self._events.remove_rule(rule.name)
                        self._report(success)
                        if success:
                            return
            except _Cancel:
                print("Cancelled.")

    @staticmethod
    def _preview(rule):
        print(json.dumps(rule.to_dict(), indent=2, ensure_ascii=False))

    @staticmethod
    def _report(success):
        print("Saved." if success else "Change rejected. See the log for details.")

    @staticmethod
    def _type_name(annotation):
        if annotation is Parameter.empty or annotation is Any:
            return "JSON value"
        if annotation is type(None):
            return "null"
        return getattr(annotation, "__name__", str(annotation))

    def _value(self, annotation, label, default=Parameter.empty):
        """Collect JSON-compatible input; EventManager performs rule validation."""
        optional = default is not Parameter.empty
        if optional and (
            get_origin(annotation) in (Union, UnionType)
            or (isinstance(annotation, type) and issubclass(annotation, Enum))
            or annotation is type(None)
        ):
            if self._yes(f"Use default for {label} ({default!r})?", default=True):
                return _USE_DEFAULT
        if get_origin(annotation) in (Union, UnionType):
            types = get_args(annotation)
            index = self._choose(f"TYPE FOR {label}", [self._type_name(t) for t in types])
            if index is None:
                raise _Cancel()
            return self._value(types[index], label)
        if isinstance(annotation, type) and issubclass(annotation, Enum):
            members = list(annotation)
            index = self._choose(label, [f"{m.name} = {m.value!r}" for m in members])
            if index is None:
                raise _Cancel()
            return members[index].value
        if annotation is type(None):
            return None
        if annotation is bool and not optional:
            return self._yes(label)
        suffix = f" [{default!r}]" if optional else ""
        while True:
            raw = self._read(f"{label} ({self._type_name(annotation)}){suffix}: ")
            if optional and not raw:
                return _USE_DEFAULT
            try:
                if annotation is str and optional and raw == '""':
                    # Explicitly override the default with an empty string.
                    return ""
                return parse_value(raw, annotation, enum_as_value=True)
            except (TypeError, ValueError) as exc:
                print(f"Invalid input: {exc}")

    def _definition(self, title, definitions, back="Back"):
        items = sorted(definitions, key=lambda item: item.name)
        labels = [f"{item.name} ({self._type_name(item.value_type)})"
                  f" - {item.description}" for item in items]
        index = self._choose(title, labels, back=back)
        return None if index is None else items[index]

    def _trigger(self, back="Back"):
        flag = self._definition("SELECT FLAG", self._events.get_flags(), back=back)
        if flag is None:
            return None
        if flag.value_type is type(None) or self._yes("Match any value?", default=True):
            return Trigger(flag.name)
        return Trigger(flag.name, self._value(flag.value_type, "Flag value"))

    def _condition(self, back="Back"):
        state = self._definition("SELECT STATE", self._events.get_state_definitions(), back=back)
        if state is None:
            return None
        # Operator choices mirror the currently supported comparison categories.
        operators = list(Operator) if state.value_type in (int, float, str) else [Operator.EQ, Operator.NE]
        index = self._choose("SELECT OPERATOR", [operator.value for operator in operators])
        if index is None:
            raise _Cancel()
        return Condition(state.name, operators[index], self._value(state.value_type, "Comparison value"))

    def _action(self, back="Back"):
        actions = sorted(self._events.get_actions(), key=lambda item: item.name)
        index = self._choose("SELECT ACTION", [f"{a.name} - {a.description}" for a in actions], back=back)
        if index is None:
            return None
        action = actions[index]
        arguments = {}
        parameters = action.parameters
        if parameters and all(p.default is not Parameter.empty for p in parameters):
            if self._yes("Use default arguments?", default=True):
                return RuleAction(action.name, arguments)
        for parameter in parameters:
            annotation = parameter_type(parameter, fallback=Any)
            value = self._value(annotation, parameter.name, default=parameter.default)
            if value is not _USE_DEFAULT:
                arguments[parameter.name] = value
        return RuleAction(action.name, arguments)

    @staticmethod
    def _can_add(item, existing):
        if isinstance(item, Trigger) and any(triggers_overlap(item, other) for other in existing):
            print("Duplicate or redundant trigger. Choose a different flag/value.")
            return False
        return True

    def _collect(self, title, builder, required=False):
        items = []
        print(f"\n--- {title} ---")
        while True:
            back = "Done" if items else ("Cancel" if required else "Skip")
            item = builder(back=back)
            if item is None:
                if required and not items:
                    raise _Cancel()
                return tuple(items)
            if not self._can_add(item, items):
                continue
            items.append(item)
            if not self._yes("Add another?"):
                return tuple(items)

    def _create_rule(self):
        name = self._name()
        triggers = self._collect("TRIGGERS (OR)", self._trigger, required=True)
        conditions = self._collect("CONDITIONS (AND, 0 to skip)", self._condition)
        actions = self._collect("ACTIONS", self._action, required=True)
        rule = Rule(name=name, triggers=triggers, conditions=conditions, actions=actions)
        self._preview(rule)
        if self._yes("Save rule?", default=True):
            self._report(self._events.add_rule(rule))

    @staticmethod
    def _item_label(item):
        if isinstance(item, Trigger):
            value = "any" if item.value is _ANY_VALUE else repr(item.value)
            return f"{item.flag} = {value}"
        if isinstance(item, Condition):
            return f"{item.state} {item.operator.value} {item.value!r}"
        return f"{item.name}({', '.join(f'{k}={v!r}' for k, v in item.arguments.items())})"

    def _edit_items(self, title, original, builder):
        items = list(original)
        while True:
            print(f"\n--- {title} ---")
            for i, item in enumerate(items, 1):
                print(f"{i}. {self._item_label(item)}")
            if not items:
                print("(empty)")
            choice = self._choose("EDIT ITEMS", ["Add", "Replace", "Remove", "Move"], back="Done")
            if choice is None:
                return tuple(items)
            try:
                if choice == 0:
                    item = builder()
                    if item is not None and self._can_add(item, items):
                        items.append(item)
                    continue
                if not items:
                    print("No items to edit.")
                    continue
                index = self._choose("SELECT ITEM", [self._item_label(item) for item in items])
                if index is None:
                    continue
                if choice == 1:
                    item = builder()
                    if item is not None and self._can_add(item, items[:index] + items[index + 1:]):
                        items[index] = item
                elif choice == 2:
                    del items[index]
                else:
                    target = self._choose("MOVE TO POSITION", [str(i + 1) for i in range(len(items))])
                    if target is not None:
                        items.insert(target, items.pop(index))
            except _Cancel:
                print("Item change cancelled.")

    def _modify_rule(self, rule):
        # get_rules() already returns independent copies, including nested arguments.
        original_name = rule.name
        while True:
            choice = self._choose(f"EDIT: {rule.name}", [
                "Change name", "Edit triggers", "Edit conditions", "Edit actions",
                "Preview rule", "Save changes"
            ], back="Discard changes")
            if choice is None:
                if self._yes("Discard draft?", default=True):
                    return False
                continue
            try:
                if choice == 0:
                    rule.name = self._name()
                elif choice == 1:
                    rule.triggers = self._edit_items("TRIGGERS", rule.triggers, self._trigger)
                elif choice == 2:
                    rule.conditions = self._edit_items("CONDITIONS", rule.conditions, self._condition)
                elif choice == 3:
                    rule.actions = self._edit_items("ACTIONS", rule.actions, self._action)
                elif choice == 4:
                    self._preview(rule)
                elif choice == 5:
                    self._preview(rule)
                    if self._yes("Save changes?", default=True):
                        success = self._events.modify_rule(original_name, rule)
                        self._report(success)
                        if success:
                            return True
            except _Cancel:
                print("Edit cancelled.")
