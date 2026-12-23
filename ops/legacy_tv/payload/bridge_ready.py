#!/usr/bin/python2.7
"""Confirm this one Pi preview boot only after actual loopback/kiosk readiness."""
from __future__ import print_function
import argparse
import json
import math
import os
import pwd
import re
import shlex
import stat
import subprocess
import sys
import time
try:
    from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
    from urllib.parse import urlsplit, parse_qsl
except ImportError:
    from urllib2 import Request, build_opener, ProxyHandler, HTTPRedirectHandler
    from urlparse import urlsplit, parse_qsl

HEALTH = 'http://127.0.0.1:8765/api/health'
PAGE_PATH = '/sky-deck-demo.html'
LIVE_URL = 'http://127.0.0.1:8765' + PAGE_PATH + '?legacy=1&view=aircraft'
DEMO_URL = LIVE_URL + '&demo=flights'
PROFILE = '/home/pi/.cache/skydeck-preview/chromium'
CONFIRMED = '/run/skydeck-preview-confirmed'
RETURNING = '/run/skydeck-preview-returning'
EXECUTABLES = frozenset(('/usr/lib/chromium-browser/chromium-browser',
                         '/usr/lib/chromium-browser/chromium-browser-v7',
                         '/usr/lib/chromium/chromium', '/usr/bin/chromium-browser'))


def monotonic():
    function = getattr(time, 'monotonic', None)
    return function() if function is not None else os.times()[4]


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def health_ok(opener=None):
    response = None
    try:
        opener = opener if opener is not None else build_opener(ProxyHandler({}), NoRedirect())
        response = opener.open(Request(HEALTH, headers={'Accept': 'application/json'}), timeout=1)
        if response.getcode() != 200 or response.geturl() != HEALTH:
            return False
        body = response.read(8193)
        if len(body) > 8192:
            return False
        value = json.loads(body.decode('utf-8'))
        return isinstance(value, dict) and value.get('service') == 'sky-deck' and value.get('status') == 'ok'
    except Exception:
        return False
    finally:
        if response is not None:
            response.close()


def profile_safe(profile, uid):
    try:
        item = os.lstat(profile)
        return stat.S_ISDIR(item.st_mode) and item.st_uid == uid and not item.st_mode & 0o022
    except OSError:
        return False


def page_argument(value):
    # This is an explicit two-value allowlist, not an open query-parameter parser.
    return value in (LIVE_URL, DEMO_URL)


def renderer_descendant(uid, main_pid, proc_root='/proc'):
    """A native profile-lock dialog has a main process but no page renderer."""
    parents, renderers = {}, []
    try:
        names = os.listdir(proc_root)
    except OSError:
        return False
    for name in names:
        if not name.isdigit():
            continue
        directory = os.path.join(proc_root, name)
        try:
            info = os.lstat(directory)
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != uid:
                continue
            with open(os.path.join(directory, 'status'), 'rb') as stream:
                status = stream.read(32769)
            if len(status) > 32768:
                continue
            values = dict(line.split(b':', 1) for line in status.splitlines() if b':' in line)
            parents[int(name)] = int(values[b'PPid'].strip())
            executable = os.readlink(os.path.join(directory, 'exe'))
            if executable not in EXECUTABLES:
                continue
            with open(os.path.join(directory, 'cmdline'), 'rb') as stream:
                body = stream.read(16385)
            if len(body) > 16384:
                continue
            args = [part.decode('utf-8') for part in body.split(b'\0') if part]
            if len(args) == 1 and args[0].startswith(executable + ' '):
                args = shlex.split(args[0])
            types = []
            for index, value in enumerate(args):
                if value.startswith('--type='):
                    types.append(value.split('=', 1)[1])
                elif value == '--type' and index + 1 < len(args):
                    types.append(args[index + 1])
            if types == ['renderer']:
                renderers.append(int(name))
        except (OSError, IOError, UnicodeError, ValueError, KeyError):
            continue
    for renderer in renderers:
        current, seen = renderer, set()
        for unused in range(32):
            if current in seen or current not in parents:
                break
            seen.add(current)
            current = parents[current]
            if current == int(main_pid):
                return True
    return False


def has_kiosk(uid, proc_root='/proc', profile=PROFILE):
    """Check the real Chromium browser process, not a renderer/command substring."""
    try:
        names = os.listdir(proc_root)
    except OSError:
        return False
    for name in names:
        if not name.isdigit():
            continue
        directory = os.path.join(proc_root, name)
        try:
            item = os.lstat(directory)
            if not stat.S_ISDIR(item.st_mode) or item.st_uid != uid:
                continue
            executable = os.readlink(os.path.join(directory, 'exe'))
            if executable not in EXECUTABLES:
                continue
            with open(os.path.join(directory, 'cmdline'), 'rb') as stream:
                body = stream.read(16385)
            if len(body) > 16384:
                continue
            args = [part.decode('utf-8') for part in body.split(b'\0') if part]
            # Chromium60 rewrites its title into a single flattened argv value.
            # Parse that display form only after verifying the actual executable.
            if len(args) == 1 and args[0].startswith(executable + ' '):
                args = shlex.split(args[0])
            if not args or os.path.basename(args[0]) not in ('chromium', 'chromium-browser', 'chromium-browser-v7'):
                continue
            if '--kiosk' not in args or any(value == '--type' or value.startswith('--type=') for value in args):
                continue
            profiles = []
            for index, value in enumerate(args):
                if value.startswith('--user-data-dir='):
                    profiles.append(value.split('=', 1)[1])
                elif value == '--user-data-dir' and index + 1 < len(args):
                    profiles.append(args[index + 1])
            pages = [value for value in args if re.match(r'^[A-Za-z][A-Za-z0-9+.-]*:', value)]
            if (profiles == [profile] and len(pages) == 1 and page_argument(pages[0])
                    and renderer_descendant(uid, int(name), proc_root)):
                return True
        except (OSError, IOError, UnicodeError, ValueError):
            continue
    return False


def marker_confirmed(path=CONFIRMED):
    try:
        item = os.lstat(path)
        return stat.S_ISREG(item.st_mode) and item.st_uid == 0 and not item.st_mode & 0o022
    except OSError:
        return False


def stop_child(child):
    if child.poll() is None:
        child.terminate()
        until = monotonic() + 1
        while child.poll() is None and monotonic() < until:
            time.sleep(.05)
        if child.poll() is None:
            child.kill()
    child.wait()


def touch_executable():
    # Old unmerged Raspbian may use /bin; never expand a user-controlled PATH.
    for candidate in ('/usr/bin/touch', '/bin/touch'):
        try:
            item = os.stat(candidate)
            if (stat.S_ISREG(item.st_mode) and item.st_uid == 0 and not item.st_mode & 0o022
                    and os.access(candidate, os.X_OK)):
                return candidate
        except OSError:
            pass
    return None


def touch_marker(popen=subprocess.Popen, clock=monotonic, sleep=time.sleep):
    if os.path.lexists(RETURNING):
        return False
    if os.path.lexists(CONFIRMED):
        return marker_confirmed()
    child = None
    try:
        executable = touch_executable()
        if executable is None:
            return False
        with open(os.devnull, 'wb') as discard:
            child = popen(['/usr/bin/sudo', '-n', executable, CONFIRMED],
                          stdin=discard, stdout=discard, stderr=discard, close_fds=True)
            until = clock() + 3
            while child.poll() is None and clock() < until:
                sleep(.05)
            return child.poll() == 0 and marker_confirmed() and not os.path.lexists(RETURNING)
    except (OSError, IOError):
        return False
    finally:
        if child is not None:
            stop_child(child)


def confirm_once(uid, proc_root='/proc', profile=PROFILE, health=health_ok, touch=touch_marker):
    if os.path.lexists(RETURNING):
        return False
    if not profile_safe(profile, uid) or not has_kiosk(uid, proc_root, profile):
        return False
    return health() and touch()


def wait_for_ready(timeout, checker, clock=monotonic, sleep=time.sleep):
    deadline = clock() + timeout
    # A fixed iteration bound also protects Python2 fallback clocks from jumps.
    for unused in range(int(math.ceil(timeout * 4)) + 1):
        if checker():
            return True
        remaining = deadline - clock()
        if remaining <= 0:
            return False
        sleep(min(.25, remaining))
    return False


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--timeout', type=int, default=30)
    args = parser.parse_args(argv)
    if not 1 <= args.timeout <= 45:
        return 2
    try:
        account = pwd.getpwnam('pi')
        if os.getuid() != account.pw_uid or os.getuid() == 0:
            return 2
        okay = wait_for_ready(args.timeout, lambda: confirm_once(account.pw_uid))
    except Exception:
        return 2
    print('SkyDeck preview ready' if okay else 'SkyDeck preview not ready')
    return 0 if okay else 1


if __name__ == '__main__':
    sys.exit(main())
