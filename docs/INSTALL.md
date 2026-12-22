# Raspberry Pi installation

This guide follows the Zero 2 W build tested on Raspberry Pi OS Lite 64-bit, Debian 13 Trixie and Python 3.13. Start with a spare card. Keep a working card and a backup until the new setup passes the reboot test.

## 1. Check the hardware first

Use BCM numbers. Disconnect power before changing wiring.

| Component | Connection on the reference build |
| --- | --- |
| Waveshare 7.5-inch V2 | SPI0 CE0 (8), MOSI (10), clock (11), BUSY 24, RESET 17, DC 25, power control 4 |
| Buttons 1–4 | 7, 27, 22, 23 to ground |
| Red and blue status LEDs | 5, 13 |
| Additional LEDs 1–5 | 12, 26, 20, 16, 6 |
| BME280 | I²C bus 1 at 0x76 |
| MAX98357A | I²S clock 18, frame sync 19, data out 21 |

GPIO4 controls the display power circuit. Use the panel's proper power supply. The [hardware directory](../hardware/README.md) contains the Python driver, overlay source and audio configuration. This guide assumes a fresh card. Preserve existing configuration before adapting it to another installation.

## 2. Prepare the OS

Configure 2.4 GHz Wi-Fi, SSH, a local user and the correct time zone in Raspberry Pi Imager. Run the following on the Pi as the service user.

```bash
sudo apt update
sudo apt install -y git openssl python3-venv python3-pip python3-dev \
  python3-pil python3-psutil python3-gpiozero python3-lgpio python3-spidev \
  python3-smbus2 i2c-tools device-tree-compiler alsa-utils sox libsox-fmt-all fonts-dejavu-core
sudo raspi-config nonint do_spi 0
sudo raspi-config nonint do_i2c 0
python3 -c 'import RPi.GPIO, gpiozero, lgpio, spidev'
```

If only the RPi.GPIO import fails, install the OS package providing that module for your board. The tested build uses rpi-lgpio. Avoid installing two providers of RPi.GPIO together.

### Get the release and hardware files

This example pins the tested v3.0.1 release. For newer releases, read the release notes before changing the tag.

```bash
cd ~
git clone --depth 1 --branch v3.0.1 https://github.com/HyenaPirate/lisu-epaper-display.git epaper-display
cd ~/epaper-display
cat VERSION
git rev-parse HEAD:release.pub
git hash-object release.pub
```

Compare both key IDs with a trusted independent copy, for example the maintainer's original checkout. Stop if they differ. A detached HEAD is expected.

The original v3.0.1 tag predates the hardware directory. For this tag, retrieve only that directory from the project's main branch. This leaves the application code and signing key at the selected release. Record the hardware commit for future installations. A tag already containing hardware skips this step.

```bash
if [ ! -d hardware ]; then
    git fetch --depth 1 origin main &&
    git restore --source=FETCH_HEAD --worktree -- hardware &&
    git rev-parse FETCH_HEAD
fi
(cd hardware/waveshare && sha256sum -c SHA256SUMS)
```

Stop if any check fails. Keep the driver in the external location used by the bundled system service. The copy below preserves existing files. On a used card, check for a conflicting driver before proceeding.

```bash
driver="$HOME/e-Paper/RaspberryPi_JetsonNano/python/lib"
mkdir -p "$driver"
cp -Rn hardware/waveshare/waveshare_epd "$driver/"
(cd "$driver" && sha256sum -c "$HOME/epaper-display/hardware/waveshare/SHA256SUMS")
dtc -@ -I dts -O dtb -o ~/i2s-free-gpio20.dtbo hardware/overlays/i2s-free-gpio20.dts
sha256sum ~/i2s-free-gpio20.dtbo
```

Verify the result against the [reference overlay](../hardware/README.md#verify-the-overlay) before copying it to the boot partition.

```bash
sudo cp -n /boot/firmware/config.txt /boot/firmware/config.txt.before-epaper
sudo cp ~/i2s-free-gpio20.dtbo /boot/firmware/overlays/
ls /boot/firmware/overlays/{max98357a,spi0-1cs,i2s-free-gpio20}.dtbo
sudo nano /boot/firmware/config.txt
```

Under the final `[all]` section add each missing line once. Keep the existing SPI and I²C settings.

```ini
dtoverlay=max98357a,no-sdmode
dtoverlay=spi0-1cs
dtoverlay=i2s-free-gpio20
```

Reboot with `sudo reboot`, reconnect and verify the devices.

```bash
ls /dev/spidev0.0
i2cdetect -y 1
aplay -l
pinctrl get 7
pinctrl get 20
timedatectl
```

Look for address 76, MAX98357A, two available input pins and the correct local time. If either pin is still assigned to a peripheral, fix the overlay before starting the application.

## 3. Configure the speaker

Check the amplifier card number in `aplay -l`. The example assumes card 0, device 0. If you have an existing `~/.asoundrc`, merge the two PCM definitions into it. Otherwise copy the example and adjust `hw:0,0` if needed.

```bash
cp -n ~/epaper-display/hardware/audio/asoundrc ~/.asoundrc
nano ~/.asoundrc
```

Test with a brief low-volume tone.

```bash
sox -n -t raw -r 44100 -c 2 -e signed-integer -b 16 -L - \
  synth 0.3 sine 800 vol 0.05 | aplay -D epaper -q -t raw -f S16_LE -r 44100 -c 2
```

## 4. Prepare Python

Return to the application directory. Keep the hardware libraries supplied by Raspberry Pi OS visible to the virtual environment.

```bash
cd ~/epaper-display
python3 -m venv --system-site-packages ~/epaper-venv
source ~/epaper-venv/bin/activate
python -m pip install RPi.bme280==0.2.4 paho-mqtt==2.1.0
printf '%s\n' "$HOME/e-Paper/RaspberryPi_JetsonNano/python/lib" > \
  "$(python -c 'import sysconfig; print(sysconfig.get_path("purelib"))')/waveshare.pth"
python -c 'import bme280, smbus2, paho.mqtt.client, PIL, psutil; from waveshare_epd import epd7in5_V2; print(epd7in5_V2.__file__)'
mkdir -p storage/data storage/assets/{audio,images,files}
```

## 5. Connect and test

Use a private MQTT broker reachable by both the Pi and Home Assistant. Default port 1883, topic root `epaper-display`. Restrict access to trusted clients. Panel commands allow file changes, rule edits and console access. The reference build uses a trusted network. Keep the broker off the public internet.

Replace the example hostname with the broker's resolvable name or reserved address. An existing saved MQTT setting takes precedence over the file default.

```bash
broker=broker.example.local
getent hosts "$broker" && printf '%s\n' "$broker" > storage/data/broker.txt
```

If lookup fails, correct the address first. Run `python main.py` and enter these commands in the application console.

```text
mode_set Clock
mode_status
mqtt_status
exit
```

Wait for the first clock frame and a connected broker before exiting. A new interactive session can start without a mode. The service selects its startup mode automatically.

## 6. Enable the service

The following adapts the bundled unit for a standard Linux user with a home directory under /home. Check the generated paths before installation. The venv interpreter must appear in both service commands.

```bash
cd ~/epaper-display
sed -e "s|/home/pi/|$HOME/|g" \
    -e "s|^User=pi$|User=$(id -un)|" \
    -e "s|/usr/bin/python3|$HOME/epaper-venv/bin/python3|g" \
    communication/epaper-display.service > ~/epaper-display.service
cat ~/epaper-display.service
sudo systemd-analyze verify "$HOME/epaper-display.service"
```

After successful validation, install and start it.

```bash
sudo install -m 0644 ~/epaper-display.service /etc/systemd/system/epaper-display.service
sudo systemctl daemon-reload
sudo systemctl enable --now epaper-display
sudo journalctl -u epaper-display -n 40 --no-pager
```

Media transfers default to HTTP on port 8123 at the broker host. For a separate HA server, run `sudo systemctl edit epaper-display` and set the reachable origin in a drop-in, then restart the service. Use a certificate trusted by the Pi for HTTPS.

```ini
[Service]
Environment="EPAPER_HA_URL=https://ha.example.org"
```

## 7. Acceptance test

Reboot once. Confirm the clock advances, MQTT reconnects, and an LED responds from HA. Save a dashboard, switch modes and return to it. Select **Restore previous**, display Calendar until it activates, and reboot again to verify restoration. See [operations](OPERATIONS.md) for recovery, scheduled reboots and release checks.
