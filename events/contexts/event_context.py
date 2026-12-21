from events import events


class EventContext:
    """Base class for self-registering manager contexts."""

    def __init__(self):
        events.register_context(type(self))
