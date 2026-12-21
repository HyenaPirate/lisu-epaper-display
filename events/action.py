from dataclasses import dataclass
from inspect import signature
from typing import Callable, Any


@dataclass(frozen=True)
class Action:

    name: str
    function: Callable[..., Any]
    arguments: tuple[str, ...] = ()
    description: str = ""
    remote_access: bool = False

    def validate_arguments(self, arguments: dict):

        if not isinstance(arguments, dict):
            raise TypeError("Expected dictionary of arguments")

        for name in arguments:
            if name not in self.arguments:
                raise ValueError(
                    f"Unknown argument '{name}' for action '{self.name}'"
                )

        signature(self.function).bind(**arguments)

    def execute(self, arguments: dict):

        self.validate_arguments(arguments)

        return self.function(**arguments)

    @property
    def parameters(self):
        params = signature(
            self.function,
            eval_str=True
        ).parameters

        return tuple(
            params[name]
            for name in self.arguments
        )