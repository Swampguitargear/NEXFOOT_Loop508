# NEXFOOT Loop 508

Unofficial firmware that turns a **LIVTRA Nexfoot** into the foot controller of the **Loop 508** looper, over USB.

> **Unofficial, first version.** Tested on a PC only, not yet on a real pedal. You install it at your own risk.

![Tracks 1 to 4: playing, recording, overdubbing and stopped](docs/screens/screen-looping.png) ![Waiting for the app](docs/screens/screen-waiting.png)

## Use

The pedal starts by waiting for Loop 508. Open the app on the PC and the four tracks come alive.

| Control | Does |
| --- | --- |
| Switches A, B, C, D | tap: record, play, overdub. Hold half a second: stop. Hold 2 seconds: clear |
| EDIT | tracks 1-4 or 5-8. The pedal remembers its half, so two pedals keep theirs |
| Hold EDIT for 3 seconds | the normal Nexfoot modes |

To come back from the normal modes, double-press EDIT (MIDI, PEDAL, Loop 508), or switch the pedal off and on.
While it waits for the app, the pedal sends no notes or controllers.

The ring shows the position in the loop: red is recording, yellow overdubbing, green playing.

## Install

From the Loop 508 app, or with the Windows updater under [Releases](../../releases/latest):

1. Connect only this Nexfoot by USB, straight to the PC. Switch it off, then hold its power button for two seconds
   while it starts. The screen stays dark in update mode.
2. Run the updater and follow its window. It saves a full backup first and does not touch the recovery area.

The backup holds your presets and Bluetooth keys, so keep it private.
Read [Recovery and updates](docs/recovery.md) before you start.

## Protocol

A [DAW mode](NEXFOOT_SYSEX_API.md) session with host ID 5. Differences from other hosts:

- The `DAW_MODE` reply has a ninth byte: `0` for tracks 1-4, `1` for 5-8.
- `DAW_UPDATE` op `06 HALF` changes that and keeps it.
- The pedal draws rings from the cards' value text, meter, colour and lit flag. Titles and labels are not shown.
- CC 127 value 1 on channel 16 means that the pedal is waiting for the app again.

## Develop

- `md400_loop508_view.h`: the screen. Preview: `python tools/preview_loop508.py out`
- `ble_trans.c`, "Loop 508": the session. Test: `python tests/test_loop508.py`
- [LIVTRA's original README](docs/upstream-readme.md) covers building and the rest of the firmware.

Based on [LIVTRA's Nexfoot firmware](https://github.com/LIVTRA-Audio/Nexfoot). Apache-2.0; see [NOTICE](NOTICE).
Not affiliated with LIVTRA, BOSS or Roland.
