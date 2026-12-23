#!/usr/bin/python2.7
"""Use only the Pi-local tunnel URL as the existing unprivileged pi user."""
from __future__ import print_function
import os
import pwd
import subprocess
import sys
import time
try:
    from urllib.request import urlopen
except ImportError:
    from urllib2 import urlopen

URL = 'http://127.0.0.1:8765/sky-deck-demo.html?legacy=1&view=aircraft'


def main():
    account = pwd.getpwnam('pi')
    if os.getuid() != account.pw_uid or os.getuid() == 0:
        raise RuntimeError('Kiosk must run as pi, never root')
    cache = '/home/pi/.cache/skydeck-preview'
    if not os.path.isdir(cache):
        os.makedirs(cache, 0o700)
    log = open(os.path.join(cache, 'kiosk.log'), 'a')
    os.dup2(log.fileno(), 1)
    os.dup2(log.fileno(), 2)
    while True:
        try:
            response = urlopen(URL, timeout=2)
            response.close()
            break
        except Exception:
            time.sleep(2)
    for args in (['s', 'off'], ['s', 'noblank'], ['-dpms']):
        try:
            subprocess.call(['/usr/bin/xset'] + args)
        except OSError:
            pass
    command = ['/usr/bin/chromium-browser', '--kiosk', '--no-first-run',
               '--no-default-browser-check', '--disable-background-networking',
               '--disable-sync', '--disable-translate', '--disable-default-apps',
               '--disable-component-update', '--metrics-recording-only',
               '--user-data-dir=' + os.path.join(cache, 'chromium'), URL]
    sys.stdout.flush()
    os.execv(command[0], command)


if __name__ == '__main__':
    main()
