# Temporary modes

Stop the app and back up your project. Extract this patch into the project root.
If you have edited config.py since the uploaded snapshot, merge only the new
picture_image definition. Restart the app. No rule or settings JSON is included.

Put a picture in storage/assets/images/special.png and an MP3 in
storage/assets/audio/song.mp3. Use your actual filenames. Test at the application
console, starting with a normal mode. Wait until it is visible.

    mode_set Clock
    mode_temporary Picture 300 true '{"picture_image":"special.png"}' song.mp3
    mode_status

To end early, run mode_restore. To test without sound, omit the last argument.
To test without files, start Dashboard and run mode_temporary Clock 30 true.
To set a regular picture, set picture_image in settings, then use mode_set Picture.

The same action works via epaper-display/action/set (non-retained JSON), or as
the action inside an existing rule if you rename "arguments" to "args".

    {
      "name": "mode_temporary",
      "arguments": {
        "mode_name": "Picture",
        "duration": 300,
        "force_refresh": true,
        "overrides": {"picture_image": "special.png"},
        "audio": "song.mp3"
      }
    }

The duration in seconds begins when the first frame succeeds. If audio is given,
completion, interruption or failure also ends the session. Whichever happens
first wins. A busy audio player rejects the track and restores the normal mode.
Without duration or audio, restore manually. A separate 300 second watchdog
cancels a request still waiting to activate. Hardware operations already underway
cannot be interrupted. Force defaults to false. True forces only the first frame
on entry and automatic or explicit restoration. Display safety still applies.

A new temporary request replaces the last and keeps the normal return target.
A normal selection or stop cancels the session. The normal mode is rebuilt
from saved settings. Dashboard reconnects. If no mode was selected the app
returns to idle and the physical panel retains its last image. No session
survives a restart. Picture fits a single image with white margins and dithering.
There is no slideshow, daily scheduler or generic flag listener in this patch.

Run python -m tests.temporary_modes in a separate process to test with mock devices.
