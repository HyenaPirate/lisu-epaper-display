from dataclasses import dataclass, field
from typing import Any

from pathlib import Path
from storage.file_manager import FileManager
from events.condition import Condition, Operator
from collections.abc import Iterable
import logging


logger = logging.getLogger(__name__)

_ANY_VALUE = object()


@dataclass(frozen=True)
class Trigger:

    flag: str
    value: Any = _ANY_VALUE

    def matches(self, name: str, value: Any) -> bool:

        return (
            self.flag == name
            and (
                self.value is _ANY_VALUE
                or self.value == value
            )
        )


@dataclass(frozen=True)
class RuleAction:

    name: str
    arguments: dict = field(default_factory=dict)


@dataclass
class Rule:

    name: str

    triggers: tuple[Trigger, ...]

    conditions: tuple[Condition, ...] = ()

    actions: tuple[RuleAction, ...] = ()

    enabled: bool = True

    def matches(
        self,
        flag: str,
        value: Any,
        states: dict
    ) -> bool:

        if not self.enabled:
            return False

        if not any(
            trigger.matches(flag, value)
            for trigger in self.triggers
        ):
            return False

        return all(
            condition.evaluate(states)
            for condition in self.conditions
        )

    @classmethod
    def from_dict(cls, data: dict) -> "Rule":

        return cls(
            name=data["name"],
            enabled=data.get("enabled", True),

            triggers=tuple(
                Trigger(
                    flag=item["flag"],
                    value=item.get("value", _ANY_VALUE)
                )
                for item in data["triggers"]
            ),

            conditions=tuple(
                Condition(
                    state=item["state"],
                    operator=Operator(item["operator"]),
                    value=item["value"]
                )
                for item in data.get("conditions", [])
            ),

            actions=tuple(
                RuleAction(
                    name=item["name"],
                    arguments=item.get("args", {})
                )
                for item in data["actions"]
            )
        )

    def to_dict(self) -> dict:

        triggers = []

        for trigger in self.triggers:

            data = {"flag": trigger.flag}

            if trigger.value is not _ANY_VALUE:
                data["value"] = trigger.value

            triggers.append(data)

        return {
            "name": self.name,
            "enabled": self.enabled,

            "triggers": triggers,

            "conditions": [
                {
                    "state": condition.state,
                    "operator": condition.operator.value,
                    "value": condition.value
                }
                for condition in self.conditions
            ],

            "actions": [
                {
                    "name": action.name,
                    "args": action.arguments
                }
                for action in self.actions
            ]
        }