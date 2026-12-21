from dataclasses import dataclass
from enum import Enum

@dataclass(frozen=True)
class State:

    name: str
    value_type: type
    description: str = ""

    def validate(self, value):

        if issubclass(self.value_type, Enum):
            try:
                return self.value_type(value)
            except (ValueError, TypeError):
                raise ValueError(
                    f"Invalid value {value!r} for state '{self.name}'. "
                    f"Allowed values: "
                    f"{[member.value for member in self.value_type]}"
                ) from None

        if not isinstance(value, self.value_type):
            raise TypeError(
                f"State '{self.name}' expects "
                f"{self.value_type.__name__}, "
                f"got {type(value).__name__}."
            )

        return value