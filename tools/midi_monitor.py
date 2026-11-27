#!/usr/bin/env python3
"""
Prints the MIDI coming out of a port, with DDJ-S1 jog messages decoded.

    .venv/bin/python tools/midi_monitor.py                      # the DDJ-S1 itself
    .venv/bin/python tools/midi_monitor.py "PIONEER DDJ-ERGO"   # what the helper sends rekordbox
    .venv/bin/python tools/midi_monitor.py --list               # list MIDI sources

Ctrl+C to stop.
"""
import sys
import time

import rtmidi

JOG_NAMES = {0x01: 'rim', 0x02: 'top', 0x06: 'shift+rim', 0x07: 'shift+top'}


def main():
    midi = rtmidi.MidiIn(queue_size_limit=8192)
    ports = midi.get_ports()
    if '--list' in sys.argv:
        print('\n'.join(ports) or 'No MIDI sources')
        return
    wanted = sys.argv[1] if len(sys.argv) > 1 else 'PIONEER DDJ-S1'
    if wanted not in ports:
        sys.exit(f'"{wanted}" not found. Sources: {ports}')
    midi.open_port(ports.index(wanted))
    print(f'Listening to {wanted} (Ctrl+C to stop)')

    msb = {}
    try:
        while True:
            packet = midi.get_message()
            if not packet:
                time.sleep(0.002)
                continue
            msg = packet[0]
            text = ' '.join(f'{b:02X}' for b in msg)
            if len(msg) == 3 and msg[0] & 0xF0 == 0xB0 and wanted.endswith('DDJ-S1'):
                ch, cc, value = msg[0] & 0x0F, msg[1], msg[2]
                if cc in JOG_NAMES:
                    msb[(ch, cc)] = value
                    continue
                if cc - 0x20 in JOG_NAMES:
                    raw = (msb.get((ch, cc - 0x20), 0) << 7) | value
                    delta = raw - 16384 if raw >= 8192 else raw
                    text += f'   deck {ch + 1} {JOG_NAMES[cc - 0x20]} {delta:+d}'
            print(text, flush=True)
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
