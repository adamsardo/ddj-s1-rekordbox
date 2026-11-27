#!/usr/bin/env python3
"""
Regenerates the two rekordbox mapping files in ../mappings from the DDJ-S1 MIDI chart.

Every (function, control type) pair is checked against the mappings that ship inside
rekordbox, so a typo can't produce a row rekordbox silently drops. Needs rekordbox 7
installed in /Applications.

    python3 tools/build_mappings.py
"""
import csv
import sys
from pathlib import Path

FACTORY_DIR = Path('/Applications/rekordbox 7/rekordbox.app/Contents/Resources/MidiMappings')
OUTPUTS_DIR = Path(__file__).resolve().parent.parent / 'mappings'


def load_known_functions():
    known = set()
    for profile in FACTORY_DIR.glob('*.midi.csv'):
        with profile.open(encoding='utf-8-sig', errors='replace') as source:
            for fields in csv.reader(source):
                if len(fields) == 15 and fields[0] and not fields[0].startswith(('#', '@')):
                    known.add((fields[0], fields[2]))
    return known


class MappingBuilder:
    def __init__(self, device: str, known: set[tuple[str, str]]):
        self.device = device
        self.known = known
        self.rows: list[list[str]] = []
        self.used_inputs: set[str] = set()
        self.used_outputs: set[str] = set()

    def add(
        self,
        function: str,
        kind: str,
        inputs=(),
        outputs=(),
        *,
        global_control: bool = False,
        flags: str = '',
        label: str = '',
    ):
        assert (function, kind) in self.known, f'Unknown (function, kind): {(function, kind)}'
        row = [function, '', kind] + [''] * 12
        for codes, offset, used in [(inputs, 3, self.used_inputs), (outputs, 8, self.used_outputs)]:
            for index, code in enumerate(codes):
                assert len(code) == 4 and int(code, 16) >= 0x8000, f'Invalid MIDI code: {code}'
                assert code not in used, f'Duplicate MIDI code in {self.device}: {code} ({function})'
                used.add(code)
                row[offset + (0 if global_control else index + 1)] = code
        row[13:] = [flags, label]
        self.rows.append(row)

    def deck(self, function: str, kind: str, status: str, control: int, *, led: bool = False, flags: str = '', label: str = ''):
        codes = [f'{status}{channel}{control:02X}' for channel in (0, 1)]
        self.add(function, kind, codes, codes if led else (), flags=flags, label=label)

    def deck_led(self, function: str, kind: str, status: str, control: int, *, flags: str = '', label: str = ''):
        codes = [f'{status}{channel}{control:02X}' for channel in (0, 1)]
        self.add(function, kind, (), codes, flags=flags, label=label)

    def common(self, function: str, kind: str, code: str, *, led: bool = False, flags: str = '', label: str = ''):
        self.add(function, kind, [code], [code] if led else (), global_control=True, flags=flags, label=label)

    def write(self, destination: Path):
        with destination.open('w', newline='', encoding='utf-8') as target:
            writer = csv.writer(target, lineterminator='\r\n')
            writer.writerow(['@file', '1', self.device])
            writer.writerows(self.rows)
        print(
            f'{destination}: {len(self.rows)} rows, '
            f'{len(self.used_inputs)} inputs, {len(self.used_outputs)} outputs'
        )


def build_ddj_s1(known: set[tuple[str, str]]):
    m = MappingBuilder('PIONEER DDJ-S1', known)

    # Deck transport, cue, sync, tempo, reverse, slip, load (Ch 0 = Deck 1, Ch 1 = Deck 2)
    for function, note, led, flags, label in [
        ('PlayPause', 0x0B, True, 'Fast;', 'Play/Pause'),
        ('PlayPause', 0x47, True, 'Fast;', 'Shift + Play/Pause'),
        ('Cue', 0x0C, True, 'Fast;', 'Cue'),
        ('JumpToTrackStart', 0x48, False, 'Fast;', 'Shift + Cue'),
        ('Sync', 0x1B, True, '', 'Sync'),
        ('Master', 0x57, True, '', 'Shift + Sync: Master'),
        ('MasterTempo', 0x1A, True, '', 'Master Tempo'),
        ('KeySync', 0x56, True, '', 'Shift + Master Tempo: Key Sync'),
        ('TempoRange', 0x19, False, '', 'Tempo Range'),
        ('TempoReset', 0x55, False, '', 'Shift + Tempo Range: Tempo Reset'),
        ('Vinyl', 0x35, True, '', 'Vinyl Mode On/Off'),
        ('Slip', 0x40, True, '', 'Slip'),
        ('SlipReverse', 0x38, True, '', 'Reverse / Censor'),
        ('Reverse', 0x6A, True, '', 'Shift + Reverse'),
        ('Load', 0x3D, True, '', 'Load'),
        ('InstDoubles', 0x6F, False, '', 'Shift + Load: Instant Doubles'),
        # Loop & memory cue controls
        ('LoopIn', 0x10, True, 'Fast;', 'Loop In'),
        ('ReTrigger', 0x4C, True, 'Fast;', 'Shift + Loop In: Re-trigger'),
        ('LoopOut', 0x11, True, 'Fast;', 'Loop Out'),
        ('LoopHalf', 0x4D, True, 'Fast;', 'Shift + Loop Out: Loop 1/2x'),
        ('ReloopExit', 0x12, True, 'Fast;', 'Reloop/Exit'),
        ('LoopDouble', 0x4E, True, 'Fast;', 'Shift + Reloop/Exit: Loop 2x'),
        ('AutoLoop', 0x14, False, '', 'Press Auto Loop'),
        ('ActiveLoop', 0x50, False, '', 'Shift + press Auto Loop'),
        ('CallNext', 0x15, False, '', 'Loop Select: next memory cue/loop'),
        ('CallPrev', 0x51, False, '', 'Shift + Loop Select: prev memory cue/loop'),
        ('Memory', 0x2F, False, '', 'REC MODE: store memory cue'),
        ('Delete', 0x61, False, '', 'Shift + REC MODE: delete memory cue'),
    ]:
        m.deck(function, 'Button', '9', note, led=led, flags=flags, label=label)

    # Deck continuous / rotary / ribbon controls
    m.deck('TempoSlider', 'KnobSliderHiRes', 'B', 0x00, flags='Fast;', label='Tempo fader (14-bit)')
    m.deck('TempoSlider', 'KnobSliderHiRes', 'B', 0x05, flags='Fast;', label='Shift + tempo fader (14-bit)')
    m.deck('LoopHalfDouble', 'Rotary', 'B', 0x13, label='Turn Auto Loop: loop length')
    m.deck('LoopMove', 'Rotary', 'B', 0x4F, label='Shift + turn Auto Loop: move loop')
    m.deck('NeedleSearch', 'Value', 'B', 0x03, flags='Max=16383;', label='Needle Search ribbon')
    m.deck('VinylAdjustTouchRelease', 'KnobSlider', 'B', 0x04, label='Touch/Release knob')
    m.deck('VinylAdjustBrake', 'KnobSlider', 'B', 0x09, label='Shift + Touch/Release: Brake')

    # Deck indicators (Tempo up/down arrows, Jog spinning LED ring 1..48)
    m.deck_led('TempoUp', 'Indicator', '9', 0x1C, label='Tempo Up LED')
    m.deck_led('TempoDown', 'Indicator', '9', 0x1D, label='Tempo Down LED')
    m.deck_led(
        'JogPlayPauseIndicatorShort',
        'JogIndicator',
        'B',
        0x39,
        flags='Min=1;Max=48;Priority=100;',
        label='Jog indicator ring LED (1..48)',
    )

    # Hot Cues 1..5 (+ Shift delete)
    for pad in range(1, 6):
        m.deck(f'PAD{pad}_HotCue', 'Pad', '9', 0x29 + pad, led=True, flags='Fast;', label=f'Hot Cue {pad}')
        m.deck(f'PAD{pad}_HotCue+Shift', 'Pad', '9', 0x5B + pad, led=True, flags='Fast;', label=f'Shift + Hot Cue {pad}: delete')

    # Mixer (Ch 4). If you don't use the crossfader (e.g. both decks set to THRU), you can
    # delete the CrossFader row from the generated file.
    m.common('CrossFader', 'KnobSlider', 'B40A', label='Crossfader')
    for function, first in [('Gain', 0), ('EQHigh', 2), ('EQMid', 4), ('EQLow', 6), ('ChannelFader', 8)]:
        m.add(function, 'KnobSlider', [f'B4{cc:02X}' for cc in (first, first + 1)], label=function)
    m.add('HeadphoneCue', 'Button', ['9454', '9455'], ['9454', '9455'], label='Headphone Cue')
    m.add('ChannelLevel', 'Indicator', (), ['B469', 'B46B'], label='Channel level meters')

    # Library / Browse / Panel buttons (Ch 4)
    for function, kind, code, led, label in [
        ('Browse', 'Rotary', 'B440', False, 'Library selector'),
        ('Forward', 'Button', '9441', False, 'Press library selector'),
        ('Back', 'Button', '9442', False, 'Back'),
        ('Area', 'Button', '9443', True, 'Area Move'),
        ('AddToTagList', 'Button', '9444', False, 'Load Prepare: add to Tag List'),
        ('RelatedTracks', 'Button', '9445', False, 'Crates: Related Tracks'),
        ('PanelForward', 'Button', '9446', False, 'Files: cycle panels'),
        ('SwitchActiveWindow', 'Button', '9447', False, 'Browse: toggle Browse View'),
        ('FxPanel', 'Button', '9448', False, 'Prepare: toggle FX panel'),
    ]:
        m.common(function, kind, code, led=led, label=label)

    # FX 1 (Ch 2) & FX 2 (Ch 3) — CH SELECT (B200/B300) is translated by DDJ-S1 Jog Helper
    for unit, channel in [(1, 2), (2, 3)]:
        m.common(f'FX{unit}-1Select', 'Rotary', f'B{channel}01', label=f'FX{unit} Select effect')
        m.common(f'FX{unit}BeatUpDown', 'Rotary', f'B{channel}02', label=f'FX{unit} Parameter (beats)')
        m.common(f'FX{unit}-1', 'KnobSlider', f'B{channel}03', label=f'FX{unit} Level/Depth')
        m.common(f'FX{unit}-1On', 'Button', f'9{channel}40', led=True, label=f'FX{unit} On/Off')
        m.common(f'FX{unit}TapBeatWithLongPress', 'Button', f'9{channel}41', label=f'FX{unit} Tap tempo')

    m.write(OUTPUTS_DIR / 'PIONEER DDJ-S1.midi.csv')


def build_jog_helper(known: set[tuple[str, str]]):
    m = MappingBuilder('DDJ-S1 Jog Helper', known)

    # Jog wheels are NOT mapped here: rekordbox ignores jog rows in custom mappings. The
    # helper sends them on its "PIONEER DDJ-ERGO" port, which uses rekordbox's built-in
    # mapping. These rows are only for the helper's button-based fallback and FX switch.

    # Fallback: button-based pitch bend & search (ddj_s1_helper.py --mode nudge)
    m.deck('PitchBendUp', 'Button', '9', 0x71, label='Jog CW -> Pitch Bend Up (nudge mode)')
    m.deck('PitchBendDown', 'Button', '9', 0x72, label='Jog CCW -> Pitch Bend Down (nudge mode)')
    m.deck('SearchFwd', 'Button', '9', 0x73, label='Shift + Jog CW -> Search Forward (nudge mode)')
    m.deck('SearchRev', 'Button', '9', 0x74, label='Shift + Jog CCW -> Search Reverse (nudge mode)')

    # FX 1 & FX 2 CH SELECT switch translation (B200 / B300 -> discrete assign buttons)
    m.common('FX1Assign.CH1', 'Button', '9210', label='FX1 CH Select -> Deck 1')
    m.common('FX1Assign.CH2', 'Button', '9211', label='FX1 CH Select -> Deck 2')
    m.common('FX1Assign.MASTER', 'Button', '9212', label='FX1 CH Select -> Master')
    m.common('FX1Assign.MIC', 'Button', '9213', label='FX1 CH Select -> Mic/Aux')
    m.common('FX2Assign.CH1', 'Button', '9310', label='FX2 CH Select -> Deck 1')
    m.common('FX2Assign.CH2', 'Button', '9311', label='FX2 CH Select -> Deck 2')
    m.common('FX2Assign.MASTER', 'Button', '9312', label='FX2 CH Select -> Master')

    m.write(OUTPUTS_DIR / 'DDJ-S1 Jog Helper.midi.csv')


def main():
    if not FACTORY_DIR.is_dir():
        sys.exit(f'rekordbox 7 not found at {FACTORY_DIR}')
    OUTPUTS_DIR.mkdir(exist_ok=True)
    known = load_known_functions()
    build_ddj_s1(known)
    build_jog_helper(known)


if __name__ == '__main__':
    main()
