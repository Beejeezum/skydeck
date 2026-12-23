#!/usr/bin/python
from __future__ import print_function
import glob
import os
import sys

GAMES = frozenset(('retroarch', 'mupen64plus', 'reicast', 'ppsspp', 'ppssppsdl',
                   'scummvm', 'dosbox', 'dolphin', 'pcsx', 'pcsx_rearmed',
                   'fba2x', 'mame', 'fbneo', 'advancemame', 'amiberry',
                   'uae4arm', 'simcoupe', 'vice', 'frotz', 'openbor',
                   'prboom', 'sdlpop', 'tyrquake'))


def active_games(proc='/proc'):
    found = []
    for item in glob.glob(os.path.join(proc, '[0-9]*')):
        try:
            with open(os.path.join(item, 'cmdline'), 'rb') as handle:
                args = handle.read().split(b'\0')
            names = [os.path.basename(arg.decode('utf-8', 'replace')).lower()
                     for arg in args if arg]
            with open(os.path.join(item, 'comm'), 'r') as handle:
                comm = handle.read().strip().lower()
            if (comm in GAMES or any(name in GAMES for name in names[:1]) or
                    any(name in ('emulatorlauncher.py', 'emulatorlauncher.pyc')
                        for name in names)):
                found.append(os.path.basename(item) + ':' + comm)
        except (IOError, OSError):
            pass
    return found


if __name__ == '__main__':
    running = active_games()
    if running:
        print('SkyDeck switch blocked: emulator still running: ' + ', '.join(running))
        sys.exit(1)
