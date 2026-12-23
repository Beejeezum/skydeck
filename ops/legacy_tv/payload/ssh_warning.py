#!/usr/bin/python2.7
"""Clear only a stale stock SSH warning after sshd confirms key-only auth.

No password/configuration changes, UI interaction or UI-process termination. A
failed/ambiguous check always leaves the marker intact and the preview running.
"""
from __future__ import print_function
import errno
import os
import stat
import subprocess
import time

MARKER = '/run/sshwarn'
REQUIRED = ('passwordauthentication', 'challengeresponseauthentication')


def key_only_settings(output):
    try:
        if not isinstance(output, str):
            output = output.decode('utf-8', 'replace')
    except (AttributeError, UnicodeError):
        return False
    values = {}
    for line in output.splitlines():
        words = line.strip().lower().split()
        if words and words[0] in REQUIRED:
            if len(words) != 2 or words[0] in values:
                return False
            values[words[0]] = words[1]
    return all(values.get(key) == 'no' for key in REQUIRED)


def probe_sshd():
    process = subprocess.Popen(['/usr/sbin/sshd', '-T'], stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE)
    # Python2.7 has no communicate(timeout=...). A bounded poll loop keeps the
    # preview safety guard from waiting indefinitely on a verification failure.
    for unused in range(30):
        if process.poll() is not None:
            output, unused_error = process.communicate()
            return process.returncode, output
        time.sleep(.1)
    process.kill()
    process.communicate()
    return 124, b''


def clear_if_secure(marker=MARKER, probe=probe_sshd):
    if os.geteuid() != 0:
        return {'cleared': False, 'reason': 'root-required'}
    try:
        before = os.lstat(marker)
    except OSError as error:
        if error.errno == errno.ENOENT:
            return {'cleared': False, 'reason': 'marker-absent'}
        return {'cleared': False, 'reason': 'marker-unreadable'}
    if not stat.S_ISREG(before.st_mode) or before.st_uid != 0:
        return {'cleared': False, 'reason': 'non-stock-marker'}
    try:
        code, output = probe()
    except Exception:
        return {'cleared': False, 'reason': 'sshd-verification-failed'}
    if code != 0:
        return {'cleared': False, 'reason': 'sshd-verification-failed'}
    if not key_only_settings(output):
        return {'cleared': False, 'reason': 'password-auth-enabled-or-unproven'}
    try:
        after = os.lstat(marker)
        if ((before.st_dev, before.st_ino) != (after.st_dev, after.st_ino) or
                not stat.S_ISREG(after.st_mode) or after.st_uid != 0):
            return {'cleared': False, 'reason': 'marker-changed'}
        os.unlink(marker)
    except OSError:
        return {'cleared': False, 'reason': 'marker-changed-or-unremovable'}
    return {'cleared': True, 'reason': 'effective-password-and-challenge-auth-disabled'}


def main():
    result = clear_if_secure()
    print('SkyDeck SSH warning: ' + result['reason'])
    # Verification failure must not stop the unrelated four-minute safety net.
    return 0


if __name__ == '__main__':
    main()
