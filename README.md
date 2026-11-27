# Pioneer DDJ-S1 in rekordbox, with working jog wheels (macOS)

The DDJ-S1 is a Serato-era controller that rekordbox doesn't support. You can map most of it with rekordbox's MIDI mapping, but the jog wheels never work, however you map them. This repo has a full mapping for the DDJ-S1 and a small helper that gets the jog wheels working: scratch, pitch bend, and fast search.

Tested with rekordbox 7.2.20 on macOS 27 (Apple silicon), Core plan.

## What you get

- **Jog wheels**
  - Touch the platter and move it to scratch (Vinyl mode on).
  - Touch the platter with Vinyl off, or turn the outer rim, to bend pitch.
  - Shift + jog does fast search, forwards and back, even while paused.
- **The rest of the controller**: play/cue, sync, master tempo/key sync, tempo fader, Vinyl, slip, reverse, load and instant doubles, loops (in/out/reloop, auto loop, halve/double, move, memory cues), hot cues 1–5 (Shift deletes), the needle search ribbon, touch/release and brake, gain, EQ, channel faders, crossfader, headphone cue, level meters, the browse knob and library buttons, both FX units, and FX CH SELECT. Most buttons have LED feedback, and the jog ring LED is mapped too.

How well tested: scratching in Vinyl mode and fast search are confirmed on real hardware. Pitch bend uses the same built-in rekordbox handling but hasn't been specifically checked while a track plays. The other controls were mapped from Pioneer's DDJ-S1 MIDI chart. Most have been used on real hardware, but not every one has been checked. If something's off, please open an issue.

## Why a helper is needed

rekordbox ignores jog wheel rows in custom MIDI mappings. You can add `JogScratch` / `JogTouch` rows and rekordbox keeps them in the file, but they never move a deck, whatever format the controller sends. Buttons, knobs and faders on the same device work fine. This is a known limitation for third-party controllers.

rekordbox does handle jogs for controllers it ships a built-in mapping for, and it picks that mapping by the MIDI device's name. So the helper:

1. reads the DDJ-S1, which sends jogs as 14-bit signed values,
2. converts them to the 7-bit format Pioneer's own controllers use,
3. sends them on a virtual MIDI port called **`PIONEER DDJ-ERGO`**. That's a class-compliant controller rekordbox supports, so it uses its built-in jog handling and doesn't look for a driver.

It also listens to the Vinyl state rekordbox reports back, so the platter scratches only when Vinyl is on. Separately, it turns the DDJ-S1's 4-position FX CH SELECT switch into the buttons rekordbox expects.

The helper runs as a login item. It starts automatically, finds the DDJ-S1 when you plug it in, and restarts itself if it ever stops.

## Requirements

- macOS with `python3` (3.9 or newer; the built-in one from `xcode-select --install` is fine)
- rekordbox 7 with a plan that includes MIDI mapping (tested with Core)
- A Pioneer DDJ-S1 connected over USB

## Install

1. Get the code and run the installer:

   ```bash
   git clone https://github.com/adamsardo/ddj-s1-rekordbox.git
   cd ddj-s1-rekordbox
   ./install.sh
   ```

   The installer sets up a Python environment inside the folder and adds the login item. Keep the folder where it is afterwards. If you move it, run `./install.sh` again.

2. **Quit and reopen rekordbox.** It only picks up new MIDI devices when it starts. You may see "PIONEER DDJ-ERGO is connected". That's the helper, and it's expected.

3. Import the two mappings. In Performance mode, click **MIDI** in the top bar, then:
   - choose **PIONEER DDJ-S1** in the device menu, click **IMPORT**, and pick `mappings/PIONEER DDJ-S1.midi.csv`
   - choose **DDJ-S1 Jog Helper**, click **IMPORT**, and pick `mappings/DDJ-S1 Jog Helper.midi.csv`

   Don't add anything to **PIONEER DDJ-ERGO**. rekordbox's built-in mapping is what makes the jogs work.

4. Load a track and try the jogs. Press **VINYL** on the DDJ-S1 to switch a deck between scratching and pitch bend.

## Using it day to day

There's nothing to do. The helper runs in the background from login onwards. The only rule is that the helper has to be running when rekordbox starts, which it always is unless you uninstalled it.

The log is at `~/Library/Logs/ddj-s1-rekordbox/helper.log`. It notes when the DDJ-S1 connects or disconnects and when a deck's Vinyl mode changes.

### Jog sensitivity

Scratch and pitch bend sensitivity defaults to `0.5`. To change it, re-run the installer with a different value. Higher is more sensitive:

```bash
HELPER_ARGS="--scale 0.8" ./install.sh
```

### If you don't use the crossfader

The mapping includes the crossfader. If both decks are set to THRU and you want the crossfader ignored, delete the `CrossFader` row in rekordbox's MIDI window (or from `mappings/PIONEER DDJ-S1.midi.csv` before importing).

### Fallback mode

If a future rekordbox update stops reading jogs from the `PIONEER DDJ-ERGO` port, there's a fallback. It turns jog movement into held Pitch Bend +/- and Search buttons. You can't scratch, but nudging and searching still work:

```bash
HELPER_ARGS="--mode nudge" ./install.sh
```

## Troubleshooting

**The jogs do nothing.**
1. Check the helper is running and sees the controller:
   ```bash
   tail ~/Library/Logs/ddj-s1-rekordbox/helper.log
   ```
   You should see `Connected to PIONEER DDJ-S1`.
2. Quit and reopen rekordbox, so it starts while the helper's ports exist.
3. Check the rekordbox side without touching the controller. Load a track, pause it, then run:
   ```bash
   python3 tools/send_test_jog.py search 1
   ```
   The deck 1 playhead should jump forward. If it does, rekordbox is fine, and the problem is between the DDJ-S1 and the helper.
4. See what the DDJ-S1 sends, and what the helper passes on:
   ```bash
   .venv/bin/python tools/midi_monitor.py
   .venv/bin/python tools/midi_monitor.py "PIONEER DDJ-ERGO"
   ```

**Scratching works but touching the platter does nothing with Vinyl off.** That's expected while the track is paused. With Vinyl off, the platter bends pitch, which only does something while the track plays.

**Other controls stopped working after importing.** Make sure each file went to the right device. `PIONEER DDJ-S1.midi.csv` goes to the DDJ-S1, and `DDJ-S1 Jog Helper.midi.csv` goes to the helper.

## Uninstall

```bash
./uninstall.sh
```

This removes the login item and the Python environment. Your rekordbox mappings stay. Delete them in rekordbox's MIDI window if you want them gone.

## Files

| Path | What it is |
| --- | --- |
| `ddj_s1_helper.py` | The helper (jog translation, Vinyl tracking, FX CH SELECT) |
| `mappings/PIONEER DDJ-S1.midi.csv` | rekordbox mapping for the controller itself |
| `mappings/DDJ-S1 Jog Helper.midi.csv` | rekordbox mapping for the helper's FX switch and fallback buttons |
| `install.sh` / `uninstall.sh` | Set up or remove the login item |
| `tools/midi_monitor.py` | Prints MIDI from the DDJ-S1 (jogs decoded) or the helper |
| `tools/send_test_jog.py` | Sends fake jog movement through the helper, for testing |
| `tools/build_mappings.py` | Regenerates the mapping files and checks every function against rekordbox's own mappings |

## Windows

Not supported yet. The helper relies on creating virtual MIDI ports, which macOS can do and Windows can't without a tool like loopMIDI. In principle, two loopMIDI ports named `PIONEER DDJ-ERGO` and `DDJ-S1 Jog Helper`, plus small changes to the helper, should work, but nobody has tried it. Pull requests are welcome.

## Credits

The device-name approach was first described by DJ TechTools in 2017: [How to hack rekordbox to use any controller's jog wheels](https://djtechtools.com/2017/05/08/hack-rekordbox-use-controllers-jogwheels/).

Not affiliated with Pioneer DJ or AlphaTheta. "Pioneer", "rekordbox", "DDJ-S1" and "DDJ-ERGO" are their trademarks and are used here only to describe compatibility. This works by presenting a virtual device name to rekordbox; it doesn't modify rekordbox in any way. A rekordbox update could change this behaviour.

## License

MIT
