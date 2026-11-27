#!/usr/bin/env python3
"""
Sends fake DDJ-S1 jog movement through the running helper, so you can check rekordbox
reacts without touching the controller.

    python3 tools/send_test_jog.py search 1      # Shift + jog forward on deck 1 (works paused)
    python3 tools/send_test_jog.py search 1 -4   # ...backwards
    python3 tools/send_test_jog.py scratch 2     # touch + platter on deck 2 (needs Vinyl on)

With a track loaded and paused, `search` should visibly move the playhead.
Only needs the Python standard library.
"""
import socket
import sys
import time

CONTROLS = {'rim': 0x01, 'scratch': 0x02, 'search': 0x06}


def main():
    if len(sys.argv) < 3 or sys.argv[1] not in CONTROLS or sys.argv[2] not in ('1', '2'):
        sys.exit(__doc__)
    control, deck = sys.argv[1], int(sys.argv[2]) - 1
    delta = int(sys.argv[3]) if len(sys.argv) > 3 else 4
    count = int(sys.argv[4]) if len(sys.argv) > 4 else 300

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    addr = ('127.0.0.1', 47801)
    raw = delta & 0x3FFF
    cc = CONTROLS[control]

    def send(*message):
        sock.sendto(bytes(message), addr)

    if control == 'scratch':
        send(0x90 | deck, 0x36, 0x7F)
    for _ in range(count):
        send(0xB0 | deck, cc, raw >> 7)
        send(0xB0 | deck, cc + 0x20, raw & 0x7F)
        time.sleep(0.008)
    if control == 'scratch':
        send(0x90 | deck, 0x36, 0x00)
    print(f'Sent {count} x {control} {delta:+d} to deck {deck + 1}')


if __name__ == '__main__':
    main()
