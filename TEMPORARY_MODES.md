# Temporary pictures and sounds

To display a picture for one minute every evening, open **Events** in the [Home Assistant panel](https://github.com/HyenaPirate/lisu-epaper-display-ha). Create a rule with the values below. The example starts disabled so you can test the files before enabling it. This is one rule object. The Pi's rules file stores an array of objects.

```json
{
  "name": "Evening picture",
  "enabled": false,
  "triggers": [{"flag": "clock_minute", "value": "21:37"}],
  "conditions": [],
  "actions": [
    {
      "name": "mode_temporary",
      "args": {
        "mode_name": "Picture",
        "duration": 60,
        "force_refresh": true,
        "overrides": {"picture_image": "evening.png"}
      }
    },
    {
      "name": "audio_play_sound",
      "args": {"filename": "evening.mp3", "volume": 0.3, "wait": false}
    }
  ]
}
```

1. Upload the image and sound in **Files**. Choose them with the file pickers or sync them to the Pi. Names above are relative to the images and audio folders.
2. Select a normal mode such as Dashboard and wait until it appears.
3. For a test, set the trigger to a near-future minute on the Pi's local clock and enable the rule. Check the return to Dashboard before setting the final time.
4. To end the temporary picture early, use `mode_restore` in the Pi console. Independent audio can be stopped with `audio_stop_sound`.

## Choose the timing

- **Sound at trigger time** — The separate audio action above starts playback without waiting for the picture. The 60-second display timer starts when the first picture frame succeeds. Independent audio may outlast the picture.
- **Sound after the picture appears** — Remove the separate audio action and put `"audio": "evening.mp3"` inside the temporary action's `args`. The mode ends when the track ends, fails or is interrupted, or the duration expires, whichever comes first. Omit duration to follow the track alone.
- **Manual restoration** — Omit duration and audio. The session remains active until you restore or replace it. A request still waiting to activate is cancelled after five minutes.

A second temporary request keeps the original return target. A normal selection or stop cancels the session. Overrides apply to that session only. Forced refresh applies on entry and restoration, subject to display safety limits. A reboot discards temporary state. **Restore previous** uses the last successfully displayed regular mode.

For direct MQTT requests to `epaper-display/action/set`, send a single action with `arguments` in place of `args` and leave retain off. Use the rule format above only inside a rule.
