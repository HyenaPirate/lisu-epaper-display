# Reference hardware

The [installation guide](../docs/INSTALL.md) covers the Pi Zero 2 W build with an 800 × 480 Waveshare 7.5-inch V2, BME280 and MAX98357A. The files here are for initial setup. The signed application updater leaves the driver, firmware overlays and audio configuration alone.

| Path | Purpose |
| --- | --- |
| `overlays/i2s-free-gpio20.dts` | Select GPIO18, 19 and 21 for I²S playback and leave GPIO20 available for LED3 |
| `audio/asoundrc` | ALSA device named epaper with stereo mixing at 44100 Hz |
| `waveshare/waveshare_epd/` | Python package for this display and its power control wiring |

## Verify the overlay

The source uses the symbolic target `&i2s_pins`. The device tree compiler generates the firmware fixup automatically. This is for playback only. Hardware that receives audio on GPIO20 needs a different pin plan.

From the repository root, build a temporary copy and compare the checksum.

```bash
dtc -@ -I dts -O dtb -o ~/i2s-free-gpio20.dtbo hardware/overlays/i2s-free-gpio20.dts
sha256sum ~/i2s-free-gpio20.dtbo
```

DTC 1.7.2 reproduced the reference 273-byte file exactly. SHA-256 is `a0b70ea6e0d107d3889fd3bd76e673048d14af444d9d2deba47c62ecba7894ae`. If another compiler produces a different digest, inspect the result with `dtc -I dtb -O dts ~/i2s-free-gpio20.dtbo` before installing. Expect a fixup for i2s_pins targeting fragment 0 and pins 0x12, 0x13 and 0x15.

## Driver origin and scope

The two Python modules are the working files recovered from the reference device. They are derived from the [Waveshare e-Paper Python library](https://github.com/waveshareteam/e-Paper/tree/master/RaspberryPi_JetsonNano/python/lib/waveshare_epd). The exact original upstream commit is unknown. Both files retain the Waveshare author, permission and warranty notices. Keep these notices with any subsequent copies.

- `epdconfig.py` sets power control to BCM4. On Raspberry Pi, the normal initialization path uses gpiozero and spidev on bus 0, device 0.
- `epd7in5_V2.py` limits BUSY polling to 60 seconds by default. Partial writes validate rectangle bounds, eight-pixel horizontal alignment and buffer length. The interface takes exclusive end coordinates and sends inclusive end coordinates to the controller. The application supplies the previous frame before writing the region.
- The empty `__init__.py` keeps the standard Python package layout. Other display models, legacy drivers and compiled vendor libraries are omitted. Alternate boards and the optional native SPI path are outside this build.

Check the recovered files on Linux from the repository root.

```bash
(cd hardware/waveshare && sha256sum -c SHA256SUMS)
```

The checksums describe this snapshot. Review changes and regenerate them when deliberately updating the driver. Importing the driver initializes GPIO. Stop the display service before interactive hardware tests.
