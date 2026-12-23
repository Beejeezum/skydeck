#!/usr/bin/python2.7
"""Temporary Raspbian preview safety net; joystick devices stay read-only."""
from __future__ import print_function
import errno
import glob
import os
import select
import stat
import struct
import subprocess
import sys
import time

BOOT_LIMIT = 240.0
CHORD_SECONDS = 3.0
CHORD = frozenset((4, 5, 6, 7))
CONFIRMED = '/run/skydeck-preview-confirmed'
RETURNING = '/run/skydeck-preview-returning'


def uptime():
    with open('/proc/uptime', 'r') as handle:
        return float(handle.read().split()[0])


def confirmed(path=CONFIRMED):
    try:
        item = os.lstat(path)
        return stat.S_ISREG(item.st_mode) and item.st_uid == 0 and not item.st_mode & 0o022
    except OSError:
        return False


def fallback_due(now):
    return now >= BOOT_LIMIT and not confirmed()


class Buttons(object):
    def __init__(self):
        self.down = set()
        self.since = None

    def event(self, raw, now):
        unused_stamp, value, kind, number = struct.unpack('IhBB', raw)
        if kind & 0x7f == 1:
            if value:
                self.down.add(number)
            else:
                self.down.discard(number)
        return self.ready(now)

    def ready(self, now):
        if CHORD.issubset(self.down):
            if self.since is None:
                self.since = now
            return now - self.since >= CHORD_SECONDS
        self.since = None
        return False


def buffalo_nodes(sys_root='/sys/class/input', dev_root='/dev/input'):
    result = []
    for path in sorted(glob.glob(os.path.join(sys_root, 'js*'))):
        try:
            with open(os.path.join(path, 'device/id/vendor')) as handle:
                vendor = handle.read().strip().lower()
            with open(os.path.join(path, 'device/id/product')) as handle:
                product = handle.read().strip().lower()
            if vendor == '0583' and product == '2060':
                result.append(os.path.join(dev_root, os.path.basename(path)))
        except IOError:
            pass
    return result


def return_to_games(reason):
    try:
        marker = os.open(RETURNING, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.close(marker)
    except OSError as error:
        if error.errno != errno.EEXIST:
            raise
        # A previous interrupted request must never suppress the safety fallback.
    print('SkyDeck preview: returning to games (' + reason + ')')
    sys.stdout.flush()
    try:
        selector = '/sys/module/bcm2709/parameters/reboot_part'
        if os.path.isfile(selector):
            with open(selector, 'w') as handle:
                handle.write('8\n')
            command = ['/sbin/reboot']
        else:
            command = ['/sbin/reboot', '8']
        subprocess.call(['/bin/sync'])
        result = subprocess.call(command)
    except (IOError, OSError) as error:
        print('SkyDeck preview: clean reboot request error: ' + str(error))
        result = 1
    if result:
        os.unlink(RETURNING)
        print('SkyDeck preview: clean reboot failed; will retry')
        sys.stdout.flush()
        return False
    return True


def main():
    if os.geteuid() != 0:
        raise RuntimeError('The preview guard must run as root')
    with open('/etc/os-release') as handle:
        release = handle.read()
    if 'ID=raspbian' not in release or 'VERSION_ID="9"' not in release:
        raise RuntimeError('This temporary guard is only for the inspected Raspbian9')
    devices = {}
    next_scan = 0.0
    next_return = 0.0
    try:
        while True:
            now = uptime()
            if fallback_due(now) and now >= next_return:
                if return_to_games('unconfirmed four-minute preview'):
                    return
                next_return = now + 10.0
            if now >= next_scan:
                nodes = set(buffalo_nodes())
                for path in list(devices):
                    if path not in nodes:
                        os.close(devices.pop(path)[0])
                for path in nodes:
                    if path not in devices:
                        try:
                            # No exclusive grab: Chromium still receives every event.
                            devices[path] = (os.open(path, os.O_RDONLY | os.O_NONBLOCK), Buttons())
                        except OSError:
                            pass
                next_scan = now + 2.0
            if devices:
                ready = select.select([item[0] for item in devices.values()], [], [], .1)[0]
            else:
                ready = []
                time.sleep(.1)
            for path, item in list(devices.items()):
                descriptor, buttons = item
                try:
                    if descriptor in ready:
                        for unused in range(256):
                            try:
                                event = os.read(descriptor, 8)
                            except OSError as error:
                                if error.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                                    break
                                raise
                            if len(event) != 8:
                                raise IOError('Joystick disconnected or incomplete event')
                            buttons.event(event, now)
                    if buttons.ready(now) and now >= next_return:
                        if return_to_games('Buffalo L+R+Select+Start held three seconds'):
                            return
                        next_return = now + 10.0
                except (IOError, OSError):
                    os.close(descriptor)
                    devices.pop(path, None)
    finally:
        for descriptor, unused in devices.values():
            os.close(descriptor)


if __name__ == '__main__':
    main()
