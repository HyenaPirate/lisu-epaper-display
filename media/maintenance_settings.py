"""Definitions imported by config.py before the settings manager starts."""


def seconds(default, minimum, description):
    return {"type": int, "default": default, "minimum": minimum,
            "maximum": 31536000, "description": description}


MAINTENANCE_SETTINGS = {
    "maintenance_enabled": {
        "type": bool, "default": True,
        "description": "Enable periodic display checks and eligible reboots."
    },
    "maintenance_check_interval": seconds(60, 1, "Seconds between checks."),
    "maintenance_partial_inactivity": seconds(
        3600, 0, "Seconds idle after a partial refresh. Zero disables this check."),
    "maintenance_full_refresh_interval": seconds(
        172800, 0, "Maximum seconds since a full refresh. Zero disables this check."),
    "maintenance_reboot_enabled": {
        "type": bool, "default": False,
        "description": "Allow automatic and manually requested Pi reboots."
    },
    "maintenance_reboot_interval": seconds(
        604800, 3600, "Pi uptime in seconds before reboot, minimum one hour.")
}

RESTORE_PREVIOUS = "Restore previous"

MAINTENANCE_SETTINGS.update({
    "startup_mode": {
        "type": str, "default": "Clock",
        "choices": [
            "Clock",
            RESTORE_PREVIOUS,
            "Dashboard",
            "OfflineDashboard",
            "Picture",
            "Calendar",
            "Weather"
        ],
        "description": "Service startup mode. Restore previous uses the last successful non-temporary mode, or Clock if unavailable."
    },
    "maintenance_reboot_hour": {
        "type": int, "minimum": 0, "maximum": 23, "default": 3,
        "description": "Automatic reboot hour in Pi local time."
    },
    "maintenance_reboot_minute": {
        "type": int, "minimum": 0, "maximum": 59, "default": 0,
        "description": "Automatic reboot minute within the selected hour."
    },
    "maintenance_reboot_tolerance": {
        "type": int, "minimum": 0, "maximum": 1800, "default": 600,
        "description": "Seconds allowed short of the uptime target at the scheduled time."
    },
    "maintenance_reboot_window": {
        "type": int, "minimum": 60, "maximum": 3600, "default": 600,
        "description": "Seconds after the target time during which a reboot may start."
    },
})
