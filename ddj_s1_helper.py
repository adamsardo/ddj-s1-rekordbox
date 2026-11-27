#!/usr/bin/env python3
"""
DDJ-S1 helper for rekordbox (macOS).

rekordbox ignores jog wheel rows (JogRotate / JogTouch) in custom MIDI mappings, so a
Pioneer DDJ-S1 mapped through MIDI LEARN gets every control except the jogs. rekordbox
does read jogs from controllers it ships a built-in mapping for, and it recognises those
by MIDI port name. This helper reads the DDJ-S1 and re-sends its jog data on a virtual
port named "PIONEER DDJ-ERGO" (a class-compliant controller, so rekordbox doesn't look
for a driver), in the format that built-in mapping expects.

What it translates:

  DDJ-S1 (14-bit signed, MSB/LSB)     ->  "PIONEER DDJ-ERGO" port (7-bit)
  rim          Bn 01/21               ->  Bn 21 WheelPitchBend (0x40 +/- speed)
  platter top  Bn 02/22, touched      ->  Bn 22 JogScratch     (Vinyl mode on)
               untouched / Vinyl off  ->  Bn 23 JogPitchBend
  Shift + rim/top  Bn 06/26, 07/27    ->  Bn 27 JogSearch      (running 7-bit position)
  touch        9n 36 / Shift 9n 68    ->  9n 36 / 9n 67 JogTouch

  FX1/FX2 CH SELECT switch (B2 00 / B3 00, values 0..3) -> one-shot buttons on the
  "DDJ-S1 Jog Helper" port (92 10..13 / 93 10..12), mapped to FXnAssign.* by
  mappings/DDJ-S1 Jog Helper.midi.csv.

rekordbox reports each deck's Vinyl state back on the ERGO port (9n 15); the helper
listens for it so the platter scratches only when Vinyl mode is on.

`--mode nudge` is a fallback that doesn't use the ERGO port: jog movement becomes
held PitchBendUp/Down and SearchFwd/Rev buttons on the "DDJ-S1 Jog Helper" port. No
scratching, but it only relies on ordinary button mappings. The mode can be switched
while running by writing `platter` or `nudge` to the file `helper.mode` next to this
script.

For testing without hardware, the helper listens on UDP 127.0.0.1:47801. Each datagram
is a run of raw 3-byte MIDI messages that go through the same translation as the real
controller. A datagram starting with 0xFF skips translation and is sent as-is out of the
ERGO port. See tools/send_test_jog.py.
"""

from __future__ import annotations

import argparse
import signal
import socket
import threading
import time
from pathlib import Path
from typing import Dict, Optional, Tuple

import rtmidi

HELPER_PORT_NAME = 'DDJ-S1 Jog Helper'
JOG_PORT_NAME = 'PIONEER DDJ-ERGO'
SOURCE_SUBSTRING = 'DDJ-S1'
MODE_FILE = Path(__file__).with_name('helper.mode')
TEST_INPUT_ADDR = ('127.0.0.1', 47801)


def decode_signed_14bit(msb: int, lsb: int) -> int:
    raw = ((msb & 0x7F) << 7) | (lsb & 0x7F)
    return raw - 16384 if raw >= 8192 else raw


class DdjS1Helper:
    def __init__(self, mode: str = 'platter', scale: float = 0.5,
                 nudge_hold_ms: float = 75.0, verbose: bool = False):
        self.mode = mode
        self.scale = scale
        self.nudge_hold_s = nudge_hold_ms / 1000.0
        self.verbose = verbose

        self.lock = threading.Lock()
        self.stop_event = threading.Event()

        # Latest MSB per (channel, cc) and fractional remainder for smooth scaling
        self.msb: Dict[Tuple[int, int], int] = {}
        self.frac: Dict[Tuple[int, int], float] = {}
        # Nudge mode button holds: (channel, note) -> release time
        self.active_holds: Dict[Tuple[int, int], float] = {}
        # Current FX CH SELECT note per MIDI channel (2 = FX1, 3 = FX2)
        self.fx_assign_note: Dict[int, Optional[int]] = {2: None, 3: None}
        # Per deck: platter top touched, Vinyl mode (as rekordbox reports it), search position
        self.touched = {0: False, 1: False}
        self.vinyl = {0: True, 1: True}
        self.search_pos = {0: 0, 1: 0}

        self.rx_count = 0
        self.tx_count = 0

        # Both ports get a matching virtual input so hosts see a two-way device. rekordbox
        # sends LED feedback to them; drain it so the input queue never fills up.
        self.helper_out = rtmidi.MidiOut()
        self.helper_out.open_virtual_port(HELPER_PORT_NAME)
        self.helper_in = rtmidi.MidiIn()
        self.helper_in.open_virtual_port(HELPER_PORT_NAME)
        self.helper_in.set_callback(lambda *_: None)

        self.jog_out = rtmidi.MidiOut()
        self.jog_out.open_virtual_port(JOG_PORT_NAME)
        self.jog_in = rtmidi.MidiIn()
        self.jog_in.open_virtual_port(JOG_PORT_NAME)
        self.jog_in.set_callback(self.on_feedback)

        self.probe = rtmidi.MidiIn()  # reused for port scans
        self.source: Optional[rtmidi.MidiIn] = None
        self.source_name: Optional[str] = None

    # ---- output -------------------------------------------------------------------

    def log(self, msg: str):
        print(f'[{time.strftime("%H:%M:%S")}] {msg}', flush=True)

    def send(self, message):
        self.helper_out.send_message(message)
        self.tx_count += 1
        if self.verbose:
            self.log('helper ' + ' '.join(f'{b:02X}' for b in message))

    def send_jog(self, message):
        self.jog_out.send_message(message)
        self.tx_count += 1
        if self.verbose:
            self.log('jog    ' + ' '.join(f'{b:02X}' for b in message))

    def on_feedback(self, event, _data=None):
        msg, _ = event
        if len(msg) == 3 and msg[0] & 0xF0 in (0x80, 0x90) and msg[1] == 0x15:
            ch = msg[0] & 0x0F
            if ch in self.vinyl:
                on = msg[0] & 0xF0 == 0x90 and msg[2] > 0
                if self.vinyl[ch] != on:
                    self.vinyl[ch] = on
                    self.log(f'Deck {ch + 1} Vinyl mode {"on" if on else "off"}')

    # ---- translation --------------------------------------------------------------

    def emit_jog_rotate(self, ch: int, cc: int, delta: int):
        key = (ch, cc)
        scaled = delta * self.scale + self.frac.get(key, 0.0)
        steps = int(scaled)
        if steps == 0:
            # Always respond to the slowest movement
            steps = 1 if delta > 0 else -1
            self.frac[key] = 0.0
        else:
            self.frac[key] = scaled - steps
        while steps:
            chunk = max(-63, min(63, steps))
            self.send_jog([0xB0 | ch, cc, 0x40 + chunk])
            steps -= chunk

    def emit_jog_search(self, ch: int, delta: int):
        # rekordbox reads JogSearch ("Difference" type) as the change between successive
        # values, so send a running position rather than an offset from 0x40.
        self.search_pos[ch] = (self.search_pos[ch] + max(-60, min(60, delta))) & 0x7F
        self.send_jog([0xB0 | ch, 0x27, self.search_pos[ch]])

    def trigger_hold(self, ch: int, note: int, opposite: int):
        if (ch, opposite) in self.active_holds:
            self.send([0x90 | ch, opposite, 0x00])
            del self.active_holds[(ch, opposite)]
        if (ch, note) not in self.active_holds:
            self.send([0x90 | ch, note, 0x7F])
        self.active_holds[(ch, note)] = time.monotonic() + self.nudge_hold_s

    def release_all_holds(self):
        for ch, note in list(self.active_holds):
            self.send([0x90 | ch, note, 0x00])
        self.active_holds.clear()

    def handle_fx_ch_select(self, ch: int, value: int):
        if not 0 <= value <= (3 if ch == 2 else 2):  # FX1: CH1/CH2/MASTER/MIC, FX2: CH1/CH2/MASTER
            return
        note = 0x10 + value
        previous = self.fx_assign_note.get(ch)
        if previous == note:
            return
        if previous is not None:
            self.send([0x90 | ch, previous, 0x00])
        self.send([0x90 | ch, note, 0x7F])
        self.fx_assign_note[ch] = note

    def on_midi(self, event, _data=None):
        msg, _ = event
        if len(msg) != 3:
            return
        status, d1, d2 = msg
        kind, ch = status & 0xF0, status & 0x0F

        with self.lock:
            if kind == 0xB0 and ch in (2, 3) and d1 == 0x00:
                self.handle_fx_ch_select(ch, d2)
                return
            if ch not in (0, 1):
                return

            # Jog touch (9n 36) and Shift + jog touch (9n 68)
            if kind in (0x80, 0x90) and d1 in (0x36, 0x68):
                self.rx_count += 1
                down = kind == 0x90 and d2 > 0
                self.touched[ch] = down
                if self.mode == 'platter':
                    note = 0x36 if d1 == 0x36 else 0x67
                    self.send_jog([0x90 | ch, note, 0x7F if down else 0x00])
                return

            # 14-bit jog: MSB on 01/02/06/07, then LSB on 21/22/26/27
            if kind == 0xB0 and d1 in (0x01, 0x02, 0x06, 0x07):
                self.msb[(ch, d1)] = d2
                return
            if not (kind == 0xB0 and d1 in (0x21, 0x22, 0x26, 0x27)):
                return
            delta = decode_signed_14bit(self.msb.get((ch, d1 - 0x20), 0), d2)
            if delta == 0:
                return
            self.rx_count += 1

            if self.mode == 'platter':
                if d1 == 0x21:
                    self.emit_jog_rotate(ch, 0x21, delta)
                elif d1 == 0x22:
                    scratch = self.touched[ch] and self.vinyl[ch]
                    self.emit_jog_rotate(ch, 0x22 if scratch else 0x23, delta)
                else:
                    self.emit_jog_search(ch, delta)
            elif d1 in (0x21, 0x22):
                self.trigger_hold(ch, *((0x71, 0x72) if delta > 0 else (0x72, 0x71)))
            else:
                self.trigger_hold(ch, *((0x73, 0x74) if delta > 0 else (0x74, 0x73)))

    def set_mode(self, new_mode: str):
        new_mode = new_mode.strip().lower()
        if new_mode in ('platter', 'nudge') and new_mode != self.mode:
            with self.lock:
                self.release_all_holds()
                self.frac.clear()
                self.mode = new_mode
            self.log(f'Mode -> {new_mode}')

    # ---- connections --------------------------------------------------------------

    def ensure_source_connected(self):
        try:
            ports = [name or '' for name in self.probe.get_ports()]
        except Exception as exc:  # CoreMIDI can return half-removed ports mid-change
            self.log(f'Port scan failed ({exc}); retrying')
            return
        # Our own "DDJ-S1 Jog Helper" port also contains "DDJ-S1"; skip it.
        matches = [(i, n) for i, n in enumerate(ports)
                   if SOURCE_SUBSTRING in n.upper() and HELPER_PORT_NAME.upper() not in n.upper()]

        if self.source is not None and self.source_name not in [n for _, n in matches]:
            self.log('DDJ-S1 disconnected; waiting for it to come back')
            self.source.close_port()
            self.source = self.source_name = None
        if self.source is not None or not matches:
            return

        index, name = matches[0]
        source = rtmidi.MidiIn(queue_size_limit=8192)
        source.open_port(index)
        source.set_callback(self.on_midi)
        self.source, self.source_name = source, name
        self.log(f'Connected to {name}')

    def test_input_loop(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.bind(TEST_INPUT_ADDR)
        except OSError as exc:
            self.log(f'Test input disabled ({exc})')
            return
        sock.settimeout(0.5)
        while not self.stop_event.is_set():
            try:
                data, _ = sock.recvfrom(4096)
            except socket.timeout:
                continue
            if data[:1] == b'\xff':
                for i in range(1, len(data) - 2, 3):
                    self.send_jog(list(data[i:i + 3]))
            else:
                for i in range(0, len(data) - 2, 3):
                    self.on_midi((list(data[i:i + 3]), 0.0))
        sock.close()

    def run(self):
        MODE_FILE.write_text(self.mode + '\n', encoding='utf-8')
        mode_mtime = MODE_FILE.stat().st_mtime
        self.log(f'Ports "{HELPER_PORT_NAME}" and "{JOG_PORT_NAME}" open '
                 f'(mode={self.mode}, scale={self.scale})')
        self.ensure_source_connected()
        if self.source is None:
            self.log('DDJ-S1 not found yet; waiting for it')
        threading.Thread(target=self.test_input_loop, daemon=True).start()

        last_scan = time.monotonic()
        try:
            while not self.stop_event.is_set():
                now = time.monotonic()
                with self.lock:
                    for (ch, note), deadline in list(self.active_holds.items()):
                        if now >= deadline:
                            self.send([0x90 | ch, note, 0x00])
                            del self.active_holds[(ch, note)]

                if now - last_scan >= 0.5:
                    last_scan = now
                    try:
                        mtime = MODE_FILE.stat().st_mtime
                        if mtime != mode_mtime:
                            mode_mtime = mtime
                            self.set_mode(MODE_FILE.read_text(encoding='utf-8'))
                    except FileNotFoundError:
                        pass
                    self.ensure_source_connected()
                time.sleep(0.005)
        finally:
            with self.lock:
                self.release_all_holds()
            if self.source is not None:
                self.source.close_port()
            for port in (self.helper_in, self.helper_out, self.jog_in, self.jog_out):
                port.close_port()
            self.log(f'Stopped (received {self.rx_count}, sent {self.tx_count})')


def main():
    parser = argparse.ArgumentParser(description='Pioneer DDJ-S1 jog wheel helper for rekordbox')
    parser.add_argument('--mode', choices=('platter', 'nudge'), default='platter',
                        help='platter: full jog control (default); nudge: button-based fallback')
    parser.add_argument('--scale', type=float, default=0.5,
                        help='jog sensitivity for scratch and pitch bend (default 0.5)')
    parser.add_argument('--hold-ms', type=float, default=75.0,
                        help='nudge mode: how long a button stays held after the wheel stops')
    parser.add_argument('--verbose', action='store_true', help='log every message sent')
    args = parser.parse_args()

    helper = DdjS1Helper(args.mode, args.scale, args.hold_ms, args.verbose)
    signal.signal(signal.SIGINT, lambda *_: helper.stop_event.set())
    signal.signal(signal.SIGTERM, lambda *_: helper.stop_event.set())
    helper.run()


if __name__ == '__main__':
    main()
