from dataclasses import replace
from enum import Enum
from inspect import Parameter
from types import UnionType
from typing import Any, Union, get_args, get_origin

from .condition import Condition, Operator
from .rule import Rule, RuleAction, Trigger, _ANY_VALUE


def triggers_overlap(first: Trigger, second: Trigger) -> bool:
    """True for identical triggers or a wildcard covering another trigger."""
    if first.flag != second.flag:
        return False
    if first.value is _ANY_VALUE or second.value is _ANY_VALUE:
        return True
    first_value = first.value.value if isinstance(first.value, Enum) else first.value
    second_value = second.value.value if isinstance(second.value, Enum) else second.value
    return first_value == second_value


class RuleValidator:
    """Temporary snapshot of definitions, used only when rules enter or change."""

    def __init__(self, flags, states, actions):
        self._flags = {item.name: item for item in flags}
        self._states = {item.name: item for item in states}
        self._actions = {item.name: item for item in actions}

    @staticmethod
    def _value_matches(value, annotation):
        if annotation in (Parameter.empty, Any):
            return True
        origin = get_origin(annotation)
        if origin in (Union, UnionType):
            return any(RuleValidator._value_matches(value, part)
                       for part in get_args(annotation))
        if annotation is int:
            return type(value) is int
        if annotation is float:
            return type(value) in (int, float)
        if isinstance(annotation, type) and issubclass(annotation, Enum):
            try:
                annotation(value)
                return True
            except (TypeError, ValueError):
                return False
        if isinstance(annotation, type):
            return isinstance(value, annotation)
        # Do not silently accept annotations the validator cannot interpret.
        raise TypeError(f"Unsupported argument annotation: {annotation!r}")

    @staticmethod
    def _definition_value(definition, value):
        # Numeric JSON thresholds such as 25 are valid for float states.
        if definition.value_type is float and type(value) is int:
            value = float(value)
        if definition.value_type is int and type(value) is bool:
            raise TypeError(f"{definition.name} expects int, not bool")
        return definition.validate(value)

    def validate(self, rule: Rule, *, existing_names=()) -> Rule:
        if not isinstance(rule, Rule):
            raise TypeError("Expected Rule")
        if not isinstance(rule.name, str) or not rule.name.strip():
            raise ValueError("Rule requires a non-empty name")
        if rule.name in existing_names:
            raise ValueError(f"Duplicate rule: {rule.name}")
        if type(rule.enabled) is not bool:
            raise TypeError("enabled must be a boolean")
        if not isinstance(rule.triggers, (tuple, list)) or not rule.triggers:
            raise ValueError("Rule requires at least one trigger")
        if not isinstance(rule.conditions, (tuple, list)):
            raise TypeError("Expected a collection of conditions")
        if not isinstance(rule.actions, (tuple, list)) or not rule.actions:
            raise ValueError("Rule requires at least one action")

        triggers = []
        for trigger in rule.triggers:
            if not isinstance(trigger, Trigger):
                raise TypeError("Expected Trigger")
            if not isinstance(trigger.flag, str) or trigger.flag not in self._flags:
                raise ValueError(f"Unknown flag: {trigger.flag!r}")
            value = trigger.value
            if value is not _ANY_VALUE:
                value = self._definition_value(self._flags[trigger.flag], value)
            normalized = replace(trigger, value=value)
            if any(triggers_overlap(normalized, previous) for previous in triggers):
                raise ValueError(f"Duplicate or redundant trigger for flag '{trigger.flag}'")
            triggers.append(normalized)

        conditions = []
        for condition in rule.conditions:
            if not isinstance(condition, Condition):
                raise TypeError("Expected Condition")
            if not isinstance(condition.state, str) or condition.state not in self._states:
                raise ValueError(f"Unknown state: {condition.state!r}")
            operator = Operator(condition.operator)
            definition = self._states[condition.state]
            if operator not in (Operator.EQ, Operator.NE):
                if definition.value_type not in (int, float, str):
                    raise ValueError(f"Operator {operator.value} is not supported for {condition.state}")
            value = self._definition_value(definition, condition.value)
            conditions.append(replace(condition, operator=operator, value=value))

        for rule_action in rule.actions:
            if not isinstance(rule_action, RuleAction):
                raise TypeError("Expected RuleAction")
            if not isinstance(rule_action.name, str) or rule_action.name not in self._actions:
                raise ValueError(f"Unknown action: {rule_action.name!r}")
            action = self._actions[rule_action.name]
            action.validate_arguments(rule_action.arguments)
            for parameter in action.parameters:
                if parameter.name not in rule_action.arguments:
                    continue
                value = rule_action.arguments[parameter.name]
                if not self._value_matches(value, parameter.annotation):
                    raise TypeError(
                        f"Action {action.name}: {parameter.name} expects "
                        f"{parameter.annotation}, got {type(value).__name__}"
                    )

        return replace(rule, triggers=tuple(triggers), conditions=tuple(conditions),
                       actions=tuple(rule.actions))
