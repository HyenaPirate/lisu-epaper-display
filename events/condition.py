from dataclasses import dataclass
from enum import StrEnum
from typing import Any
import operator


class Operator(StrEnum):

    EQ = "=="
    NE = "!="
    GT = ">"
    GE = ">="
    LT = "<"
    LE = "<="


OPERATORS = {
    Operator.EQ: operator.eq,
    Operator.NE: operator.ne,
    Operator.GT: operator.gt,
    Operator.GE: operator.ge,
    Operator.LT: operator.lt,
    Operator.LE: operator.le,
}


@dataclass(frozen=True)
class Condition:

    state: str
    operator: Operator
    value: Any

    def evaluate(self, states: dict) -> bool:

        if self.state not in states:
            return False

        current_value = states[self.state]

        try:
            return bool(
                OPERATORS[self.operator](
                    current_value,
                    self.value
                )
            )

        except (TypeError, ValueError):
            return False