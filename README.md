# E-paper Display by Lisu

Python software for an 800 × 480 Waveshare 7.5-inch V2 on a Raspberry Pi Zero 2 W. The device runs its own clock, picture slideshows, weather, monthly calendar and local rules. With [the Home Assistant integration](https://github.com/Hyenapirate/lisu-epaper-display-ha), it can display live entity values, graphs and media.

## Existing devices

Keep the system service, broker settings, rules, private media and board-specific system configuration. Before replacing an older config.py, save its MQTT default privately under storage/data/broker.txt. Keep your original app as an offline backup. Use the complete tagged source for initial installation. The pi.zip release asset is for the running updater only.

## Hardware and first run

The supplied defaults reflect one wired build. Check the actual pin mapping before starting. Pin numbers are BCM.

| Component | Configuration |
| --- | --- |
| Display | SPI0 CE0, BUSY 24, RESET 17, DC 25, power control configured in the Waveshare driver |
| Buttons 1–4 | 7, 27, 22, 23 to ground |
| Status LEDs | Red 5 and blue 13 |
| Additional LEDs | 12, 26, 20, 16, 6 |
| BME280 | I²C address 0x76 |
| MAX98357A | I²S with ALSA device epaper |

The app assumes this hardware is available. Enable SPI and I²C and set up ALSA, SoX with MP3 support, DejaVu fonts, Python 3.11+ and OpenSSL 3. Install the packages in requirements.txt into the Python environment used by the service. Some GPIO and audio drivers are OS packages. The Waveshare epd7in5_V2 Python driver is separate. Preserve your working driver, including power pin and partial refresh changes.

1. Extract the latest full source release into ~/epaper-display. Confirm release.pub is from a trusted copy. Keep the system service account as the directory owner.
2. Create storage/data and write your MQTT hostname to storage/data/broker.txt. Default is localhost. The topic root is epaper-display. Use a private broker with access controls. Clients with command-topic access can change the device, request installs and manage files.
3. Set PYTHONPATH to the Waveshare Python library directory. Run python3 main.py from the project directory for interactive setup. Try help, settings and mode_status. Exit before running the service.
4. For a fresh install edit communication/epaper-display.service to match the account, home directory, interpreter and driver path. Copy it under /etc/systemd/system/, reload systemd and enable it with `sudo systemctl enable --now epaper-display`. On an existing installation with the same service_runner start and report commands, keep the installed unit.
5. Check `sudo journalctl -u epaper-display -n 60`. Leave storage/data, storage/assets and .updates on persistent storage. Never publish your deployed directory.

## Updating

The default notify policy checks stable releases at service startup and every six hours. Manual disables scheduled checks. Automatic checks and installs the latest compatible release at 03:30 Pi local time by default. Change the policy, check interval, hour and minute in settings. Keep the installation window separate from scheduled reboots. Automatic installs are independent of Home Assistant's Skip button.

| SSH from the project folder | App console | Purpose |
| --- | --- | --- |
| python3 -m updater status | update_status | Selected version and latest reported state |
| python3 -m updater check | update_check | Query GitHub |
| python3 -m updater install | update_install | Stage and apply the latest stable version |
| python3 -m updater rollback | update_rollback | Restore the previous app and block the bad version |

Check and install through SSH require the running system service. The standalone interactive console can check and report. Install and rollback use the supervisor. Settings, asset directories and panel data are shared outside all version folders. Back these up separately before migrations. Changes to program files are superseded by releases.

The base supervisor runs the selected release as a child. It verifies the signed release manifest with release.pub, checks SHA-256, accepts only protocol 1 and stages Python files in .updates/versions. It switches only after the running app exits cleanly. The startup mode must become active within 330 seconds and the process must survive a further 60 seconds. A failed or interrupted trial reverts on failure or next start. This is a startup check, not a guarantee of correct operation. The base app, current release and up to two previous release directories are retained. The stable supervisor, public key, service definition, OS packages and drivers require manual maintenance.

If repeated crashes trip safe mode, check the journal first. With the service stopped, use `python3 -m updater rollback` if there is a backup. Once fixed, remove storage/data/epaper.safe, run `sudo systemctl reset-failed epaper-display` and start the service. To boot without starting the app, put EPAPER_OFF.txt on the boot partition. Remove it when ready.

## Publishing

The target repository is Hyenapirate/lisu-epaper-display. Before the first push, authenticate the GitHub CLI and run `python3 tools/setup_signing.py` from the developer copy. This creates a private Ed25519 key outside the repository, sets the PI_RELEASE_KEY GitHub Actions secret and writes release.pub for commit and initial Pi deployment. Back up the private key securely. Never share it, put it on the Pi or paste it into chat.

Push to main for a stable release. Use another branch for unfinished work. CI runs Python checks and hardware-free tests, stamps a child commit for the release tag, signs the manifest and publishes the files. VERSION on main sets the minimum version, initially 3.0.0. Later pushes increment the latest patch unless you raise VERSION. A rerun of an already published source commit reuses its tag. Rapid pushes can be coalesced. The tag is the canonical versioned source. Protect main and restrict write access because release jobs have access to signing credentials.

See TEMPORARY_MODES.md for picture and audio rules.
