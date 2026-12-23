#!/usr/bin/python3
"""Supervise the reviewed, loopback-only Mac -> Pi reverse SSH bridge.

Does not install services, read key contents, change SSH trust, or open a LAN
listener. The Pi readiness helper must already be installed by the operator.
"""
import argparse
import os
from pathlib import Path
import re
import shlex
import signal
import stat
import subprocess
import sys
import threading
import time

SSH = '/usr/bin/ssh'
REMOTE_HELPER = '/usr/local/lib/skydeck-preview/bridge_ready.py'
FORWARD = '127.0.0.1:8765:127.0.0.1:8765'


def checked_path(value, private=False):
    """Validate metadata only; never open or print private key contents."""
    if any(ord(character) < 32 or ord(character) == 127 for character in str(value)):
        raise ValueError('Control characters in local path')
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise ValueError('Absolute paths are required')
    item = path.lstat()
    if not stat.S_ISREG(item.st_mode) or item.st_nlink != 1 or item.st_uid != os.getuid():
        raise ValueError('Unsafe local file')
    if (private and stat.S_IMODE(item.st_mode) != 0o600) or item.st_mode & 0o022:
        raise ValueError('Unsafe local file permissions')
    if item.st_size > (16384 if private else 65536) or item.st_size == 0:
        raise ValueError('Unexpected local file size')
    return str(path)


def parse_config(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--identity', required=True)
    parser.add_argument('--known-hosts', required=True)
    parser.add_argument('--host', default='raspberrypi.local')
    parser.add_argument('--fallback-host', default=None,
                        help='Optional second address of the same pinned-key Pi; never changes trust.')
    parser.add_argument('--host-key-alias', default='skydeck-tv')
    parser.add_argument('--user', default='pi', choices=['pi'])
    parser.add_argument('--remote-helper', default=REMOTE_HELPER)
    parser.add_argument('--ready-timeout', default=30, type=int)
    args = parser.parse_args(argv)
    for value in (args.host, args.host_key_alias, args.fallback_host):
        if value is None:
            continue
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.-]{0,252}', value):
            raise ValueError('Invalid SSH host')
    if (not re.fullmatch(r'/usr/local/lib/skydeck-preview/[A-Za-z0-9_-]+\.py', args.remote_helper)
            or not 5 <= args.ready_timeout <= 45):
        raise ValueError('Invalid readiness configuration')
    args.identity = checked_path(args.identity, private=True)
    args.known_hosts = checked_path(args.known_hosts)
    return args


def ssh_base(config):
    result = [SSH, '-F', '/dev/null', '-T', '-i', config.identity]
    # SSH parses -o values as configuration text even when passed as one argv.
    # Application Support paths therefore need inner configuration quoting.
    known_hosts = '"' + config.known_hosts.replace('\\', '\\\\').replace('"', '\\"') + '"'
    options = [
        'BatchMode=yes', 'IdentitiesOnly=yes', 'IdentityAgent=none',
        'StrictHostKeyChecking=yes', 'UserKnownHostsFile=' + known_hosts,
        'GlobalKnownHostsFile=/dev/null', 'HostKeyAlias=' + config.host_key_alias,
        'PasswordAuthentication=no', 'KbdInteractiveAuthentication=no',
        'ConnectTimeout=8', 'ConnectionAttempts=1', 'ServerAliveInterval=15',
        'ServerAliveCountMax=3', 'ExitOnForwardFailure=yes', 'ControlMaster=no',
        'ControlPath=none', 'ClearAllForwardings=yes', 'LogLevel=ERROR',
    ]
    for option in options:
        result.extend(['-o', option])
    return result


def forward_command(config, host=None):
    # Clear configured forwards first, then permit exactly this explicit one.
    # -F /dev/null already excludes user/system SSH configuration.
    command = ssh_base(config)
    command[command.index('ClearAllForwardings=yes')] = 'ClearAllForwardings=no'
    return command + ['-N', '-R', FORWARD, config.user + '@' + (host or config.host)]


def ready_command(config, host=None):
    remote = ' '.join(shlex.quote(value) for value in (
        '/usr/bin/python2.7', config.remote_helper, '--timeout', str(config.ready_timeout)))
    return ssh_base(config) + [config.user + '@' + (host or config.host), remote]


def stop_process(process):
    """Reap an SSH child; SSH config cannot spawn local proxy/control helpers."""
    if process is None:
        return
    if process.poll() is None:
        try:
            process.terminate()
        except ProcessLookupError:
            process.wait(timeout=3)
            return
        try:
            process.wait(timeout=3)
            return
        except subprocess.TimeoutExpired:
            process.kill()
    process.wait(timeout=3)


class Bridge:
    def __init__(self, config, popen=subprocess.Popen, clock=time.monotonic,
                 stop=None, wait=None, log=None):
        self.config, self.popen, self.clock = config, popen, clock
        self.stop = stop if stop is not None else threading.Event()
        self.wait = wait if wait is not None else self.stop.wait
        self.log = log if log is not None else lambda message: print(message, flush=True)
        self.primary = self.readiness = None
        self.active_host = None

    def spawn(self, command):
        return self.popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, close_fds=True)

    def check_ready(self):
        self.readiness = self.spawn(ready_command(self.config, self.active_host))
        deadline = self.clock() + self.config.ready_timeout + 15
        try:
            while not self.stop.is_set() and self.primary.poll() is None:
                code = self.readiness.poll()
                if code is not None:
                    return code == 0
                if self.clock() >= deadline:
                    return False
                self.wait(.2)
            return False
        finally:
            stop_process(self.readiness)
            self.readiness = None

    def one_connection(self, host=None):
        confirmed = False
        try:
            self.active_host = host or self.config.host
            self.primary = self.spawn(forward_command(self.config, self.active_host))
            self.wait(1)
            if self.stop.is_set() or self.primary.poll() is not None:
                return False
            for attempt in range(3):
                if self.stop.is_set() or self.primary.poll() is not None:
                    break
                if self.check_ready():
                    confirmed = True
                    self.log('SkyDeck TV bridge ready')
                    break
                if attempt < 2:
                    self.wait(2 ** (attempt + 1))
            if confirmed:
                while not self.stop.is_set() and self.primary.poll() is None:
                    self.wait(1)
            return confirmed
        except OSError:
            self.log('SkyDeck TV bridge unavailable; retrying')
            return False
        finally:
            stop_process(self.readiness)
            self.readiness = None
            stop_process(self.primary)
            self.primary = None
            self.active_host = None

    def run(self, max_cycles=None):
        delay, cycles = 5, 0
        hosts = [self.config.host]
        fallback = getattr(self.config, 'fallback_host', None)
        if fallback and fallback != self.config.host:
            hosts.append(fallback)
        index = 0
        try:
            while not self.stop.is_set() and (max_cycles is None or cycles < max_cycles):
                confirmed = self.one_connection(hosts[index])
                cycles += 1
                if self.stop.is_set() or (max_cycles is not None and cycles >= max_cycles):
                    break
                if confirmed:
                    index, delay = 0, 5
                    self.wait(delay)
                elif index + 1 < len(hosts):
                    index += 1
                    self.wait(1)
                else:
                    index = 0
                    self.wait(delay)
                    delay = min(60, delay * 2)
        finally:
            stop_process(self.readiness)
            stop_process(self.primary)


def main(argv=None):
    try:
        config = parse_config(argv)
    except (OSError, ValueError):
        print('SkyDeck bridge configuration is unsafe or incomplete', file=sys.stderr)
        return 2
    bridge = Bridge(config)
    for kind in (signal.SIGINT, signal.SIGTERM):
        signal.signal(kind, lambda unused_signal, unused_frame: bridge.stop.set())
    bridge.run()
    return 0


if __name__ == '__main__':
    sys.exit(main())
