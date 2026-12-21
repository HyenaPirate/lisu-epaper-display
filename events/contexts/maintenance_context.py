from events import events
from events.action import Action
from events.flag import Flag
from .event_context import EventContext


class MaintenanceContext(EventContext):
    STARTED = Flag("maintenance_started", str, "Maintenance operation started")
    COMPLETED = Flag("maintenance_completed", str, "Maintenance redraw completed")
    FAILED = Flag("maintenance_failed", str, "Maintenance operation failed")
    REBOOT_REQUESTED = Flag("maintenance_reboot_requested", str, "Pi reboot requested")

    def __init__(self, manager):
        super().__init__()
        for action in (
            Action("maintenance_status", manager.status, remote_access=True,
                   description="Show maintenance settings, uptime and display status"),
            Action("maintenance_check", manager.check,
                   description="Check scheduled maintenance now"),
            Action("maintenance_refresh", manager.refresh,
                   description="Redraw the known frame once, respecting cooldowns"),
            Action("maintenance_reboot", manager.reboot,
                   description="Request a Pi reboot if enabled, ignoring the uptime threshold"),
        ):
            events.register_action(action)
