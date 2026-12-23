#!/usr/bin/python2.7
"""Use only the Pi-local tunnel URL as the existing unprivileged pi user."""
from __future__ import print_function
import os
import pwd
import stat
import subprocess
import sys
import time
try:
    from urllib.request import urlopen
except ImportError:
    from urllib2 import urlopen

LIVE_URL = 'http://127.0.0.1:8765/sky-deck-demo.html?legacy=1&view=aircraft'
DEMO_URL = LIVE_URL + '&demo=flights'
URL = LIVE_URL
DEMO_ONCE = '/home/pi/.config/skydeck-preview/demo-flights-once'


def consume_demo_once(uid, path=DEMO_ONCE):
    """Only a private, owned, single-link literal flag can select one demo boot.

    Missing/unsafe/invalid flags select live. Consumption happens before waiting
    for the backend, so even an unsuccessful preview cannot leave demo armed.
    """
    try:
        parent = os.path.dirname(path)
        directory = os.lstat(parent)
        if (not stat.S_ISDIR(directory.st_mode) or directory.st_uid != uid
                or stat.S_IMODE(directory.st_mode) != 0o700):
            return False
        before = os.lstat(path)
        if (not stat.S_ISREG(before.st_mode) or before.st_uid != uid or before.st_nlink != 1
                or stat.S_IMODE(before.st_mode) != 0o600 or not 0 < before.st_size <= 32):
            return False
        descriptor = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))
        with os.fdopen(descriptor, 'rb') as handle:
            actual = os.fstat(handle.fileno())
            if (actual.st_dev, actual.st_ino) != (before.st_dev, before.st_ino):
                return False
            content = handle.read(33)
        if content != b'demo-flights\n':
            return False
        after = os.lstat(path)
        if ((after.st_dev, after.st_ino) != (before.st_dev, before.st_ino)
                or not stat.S_ISREG(after.st_mode) or after.st_uid != uid or after.st_nlink != 1
                or stat.S_IMODE(after.st_mode) != 0o600 or after.st_size != before.st_size
                or after.st_mtime != before.st_mtime):
            return False
        os.unlink(path)
        descriptor = os.open(parent, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
        return True
    except (OSError, IOError):
        return False


def chromium_command(url, cache):
    if url not in (LIVE_URL, DEMO_URL):
        raise ValueError('Only the two reviewed local kiosk URLs are allowed')
    return ['/usr/bin/chromium-browser', '--kiosk', '--no-first-run',
            '--no-default-browser-check', '--disable-background-networking',
            '--disable-sync', '--disable-translate', '--disable-default-apps',
            '--disable-component-update', '--metrics-recording-only',
            '--user-data-dir=' + os.path.join(cache, 'chromium'), url]


def select_url(uid, path=DEMO_ONCE):
    return DEMO_URL if consume_demo_once(uid, path) else LIVE_URL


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
    url = select_url(account.pw_uid)
    print('SkyDeck kiosk: ' + ('one-shot flight demo' if url == DEMO_URL else 'live'))
    while True:
        try:
            response = urlopen(url, timeout=2)
            response.close()
            break
        except Exception:
            time.sleep(2)
    for args in (['s', 'off'], ['s', 'noblank'], ['-dpms']):
        try:
            subprocess.call(['/usr/bin/xset'] + args)
        except OSError:
            pass
    command = chromium_command(url, cache)
    sys.stdout.flush()
    os.execv(command[0], command)


if __name__ == '__main__':
    main()
