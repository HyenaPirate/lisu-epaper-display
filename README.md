# E-paper Display by Lisu

Turn a Raspberry Pi Zero 2 W and a Waveshare 7.5-inch V2 into an 800 × 480 display. Show a clock, a calendar, a photo slideshow or a forecast. Connect [Home Assistant](https://github.com/HyenaPirate/lisu-epaper-display-ha) over MQTT to build a dashboard with live sensors, control LEDs and manage files.

[Installation](docs/INSTALL.md) · [Temporary modes and rules](TEMPORARY_MODES.md) · [Updates and recovery](docs/OPERATIONS.md) · [Releases](https://github.com/HyenaPirate/lisu-epaper-display/releases)

## Choose a mode

| Mode | What it shows |
| --- | --- |
| Clock | Local date and time |
| Calendar | A monthly grid with today highlighted, configurable week start and adjacent dates |
| Picture | A single local image or a slideshow |
| Weather | Current conditions and upcoming forecasts for multiple cities via Open-Meteo |
| Dashboard | A Home Assistant layout with text, images, clocks, calendar, weather and entity history |
| OfflineDashboard | Local device and sensor readings without a Home Assistant connection |

The Pi runs its own event rules. For example, a timed rule can show a picture for one minute and play a sound before returning to the dashboard. Local files and rules remain available without Home Assistant. Weather needs internet access to refresh and the clock needs an accurate system time.

## First installation

Use the full source from a release tag. The smaller `pi.zip` asset is for the running updater. Follow the [hardware guide](docs/INSTALL.md) before powering a new build. The [reference hardware files](hardware/README.md) include the GPIO20 overlay source, the modified Waveshare driver and an ALSA configuration. For earlier release tags, follow the hardware retrieval step in the current guide.

## Already running the display?

In **Settings**, choose a fixed `startup_mode` or **Restore previous**. The latter remembers the last ordinary mode that displayed a frame. A temporary picture leaves that choice intact. A missing or unreadable record falls back to Clock.

Open **Device → Open console** in Home Assistant and try these commands one at a time.

```text
mode_status
mqtt_status
maintenance_status
update_status
```

The service owns the hardware. Use its console while it runs. For development, work from a separate clone and read [Publishing](docs/OPERATIONS.md#publishing).
