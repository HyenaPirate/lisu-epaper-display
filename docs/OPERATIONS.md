# Running and maintaining the display

## Check the active version

From the Pi over SSH, use the base checkout and its virtual environment.

```bash
cd ~/epaper-display
source ~/epaper-venv/bin/activate
systemctl is-active epaper-display
python -m updater status
sudo journalctl -u epaper-display -b -n 50 --no-pager
```

After an update, the root VERSION file still describes the base installation. The updater reports which release is active. The service runs selected code from `.updates/versions/` with shared settings, rules and media. Avoid editing release directories or pulling into the running installation.

| SSH from the base checkout | Device console | Purpose |
| --- | --- | --- |
| `python -m updater status` | `update_status` | Read current status |
| `python -m updater check` | `update_check` | Request a GitHub check |
| `python -m updater install` | `update_install` | Request the latest eligible release |
| `python -m updater rollback` | `update_rollback` | Revert when a previous version exists |

A check is asynchronous. Wait several seconds and query status again. The initial idle report alone does not confirm a network check. SSH check and install require an active service. Offline rollback is supported with the service stopped.

## Updates

The default policy checks on startup and every six hours and reports availability. Manual disables scheduled checks. Automatic allows independent installs at 03:30 Pi local time by default. Skipping an update in Home Assistant does not turn off automatic installation on the Pi.

The updater verifies the release manifest using the pinned public key, checks the package digest and stages compatible code. The launcher waits for a successful startup frame and a further 60 seconds of operation. A failed trial reverts to the previous version and blocks the failed release. Check the logs if the display returns to an older version. The base supervisor, service unit, public key, drivers and OS packages need separate maintenance.

## Reboots and refreshes

By default, display maintenance checks once per minute, requests a full refresh after one hour of partial-refresh inactivity and sets a 48-hour full-refresh interval. Reboots start disabled. With maintenance and scheduled reboots enabled, the default is 03:00 local time after seven days of uptime, with ten minutes of early tolerance and a ten-minute execution window.

Use `maintenance_status` to see the settings and guards. The `maintenance_reboot` console action requests a real reboot. It bypasses the weekly schedule but still requires ten minutes of application uptime, an idle mode transition, no temporary mode, both enable switches and permission from logind.

### Optional unattended reboot permission

For a dedicated Debian 13 device, the following Polkit rule scopes the grant to the system service. Replace **displayuser** with its actual Linux username. Save with sudoedit as `/etc/polkit-1/rules.d/49-epaper-reboot.rules`. Only enable this if the operator trusts the service and its command sources.

```javascript
polkit.addRule(function(action, subject) {
    if (subject.user === "displayuser" &&
        subject.system_unit === "epaper-display.service" &&
        (action.id === "org.freedesktop.login1.reboot" ||
         action.id === "org.freedesktop.login1.reboot-multiple-sessions")) {
        return polkit.Result.YES;
    }
});
```

An unrelated SSH session or temporary systemd unit has a different identity. Test from the running display console only when a reboot is acceptable. Check the journal for permission errors.

## Recovery

1. To prevent startup, put an empty `EPAPER_OFF.txt` at the root of the boot partition. Remove it when ready. Three failures in five minutes can also leave `storage/data/epaper.safe`.
2. Read the journal and fix the reported error. If a previous release exists, stop the service and use the offline rollback command above. Restore a compatible backup when reverting changes to data.
3. After resolving the issue, remove the safe marker if present, reset the failure counter and start the service.

```bash
cd ~/epaper-display
rm -f storage/data/epaper.safe
sudo systemctl reset-failed epaper-display
sudo systemctl start epaper-display
```

Keep private backups of `storage/data/`, `storage/assets/`, the working driver, overlay, service, audio and boot configuration. Keep a separate copy of the trusted public key. Back up HA and its media separately. Keep the release signing secret off the device.

## Publishing

Work from a development clone. Run the tests from the repository root with Pillow and OpenSSL available.

```bash
python -m tests.test_blocks
python -m tests.temporary_modes
python -m tests.test_updates
python -m tests.test_launcher
```

Use a feature branch until ready. A release push to main runs CI, generates a versioned child commit, tags it and publishes the signed assets. VERSION sets the minimum version. The next patch is automatic. The generated tag contains the stamped version while main retains the source values. Review the release in Actions before installing.

The existing project already has a signing key. Keep release.pub tracked. Never rerun key setup during a normal update. For a new independent project, first adjust the repository references in the tools and updater, then configure the signing secret with tools/setup_signing.py. Store a private backup outside the repository. Limit access to the release workflow.
