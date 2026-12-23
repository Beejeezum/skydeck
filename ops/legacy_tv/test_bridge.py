"""Offline bridge tests: synthetic files/processes/clocks; never SSH or read keys."""
import importlib.util
import io
import json
import os
from pathlib import Path
import plistlib
import stat
import subprocess
import tempfile
import threading
import types
import unittest
import warnings
from unittest.mock import patch

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


bridge = load('test_mac_bridge', HERE / 'mac_bridge.py')
ready = load('test_pi_bridge_ready', HERE / 'payload/bridge_ready.py')


class Process:
    def __init__(self, code=None, stubborn=False):
        self.code, self.stubborn = code, stubborn
        self.terminated = self.killed = self.waited = 0
    def poll(self): return self.code
    def terminate(self):
        self.terminated += 1
        if not self.stubborn: self.code = -15
    def kill(self): self.killed += 1; self.code = -9
    def wait(self, timeout=None):
        self.waited += 1
        if self.code is None: raise subprocess.TimeoutExpired('synthetic', timeout)
        return self.code


class Clock:
    def __init__(self, callback=None): self.now = 0; self.delays = []; self.callback = callback
    def __call__(self): return self.now
    def wait(self, delay):
        self.delays.append(delay); self.now += delay
        if self.callback: self.callback(self.now)


class MacBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.identity = self.root / 'synthetic-key'; self.identity.write_text('synthetic, not an SSH key'); self.identity.chmod(0o600)
        self.hosts = self.root / 'synthetic-hosts'; self.hosts.write_text('synthetic host record'); self.hosts.chmod(0o600)
        self.args = ['--identity', str(self.identity), '--known-hosts', str(self.hosts)]
        self.config = bridge.parse_config(self.args)
    def test_only_explicit_loopback_forward_and_strict_key_trust(self):
        command = bridge.forward_command(self.config)
        self.assertEqual(command[0], '/usr/bin/ssh'); self.assertEqual(command[1:3], ['-F', '/dev/null'])
        self.assertIn('-N', command); self.assertIn('-T', command)
        self.assertEqual(command[command.index('-R') + 1], '127.0.0.1:8765:127.0.0.1:8765')
        for option in ('BatchMode=yes', 'IdentitiesOnly=yes', 'StrictHostKeyChecking=yes',
                       'PasswordAuthentication=no', 'KbdInteractiveAuthentication=no',
                       'ExitOnForwardFailure=yes', 'ServerAliveInterval=15', 'ServerAliveCountMax=3',
                       'HostKeyAlias=skydeck-tv', 'GlobalKnownHostsFile=/dev/null',
                       'IdentityAgent=none', 'ControlMaster=no', 'ControlPath=none'):
            self.assertIn(option, command)
        self.assertNotIn('-L', command); self.assertNotIn('-D', command)
        self.assertEqual(command[-1], 'pi@raspberrypi.local')
    def test_key_contents_not_opened_and_unsafe_path_metadata_rejected(self):
        with patch('builtins.open', side_effect=AssertionError('No credential content reads')):
            self.assertEqual(bridge.parse_config(self.args).identity, str(self.identity))
        self.identity.chmod(0o644)
        with self.assertRaises(ValueError): bridge.parse_config(self.args)
        self.identity.chmod(0o600); alias = self.root / 'alias'; alias.symlink_to(self.identity)
        with self.assertRaises(ValueError): bridge.checked_path(str(alias), True)
        alias.unlink(); os.link(self.identity, alias)
        with self.assertRaises(ValueError): bridge.checked_path(str(self.identity), True)
        with self.assertRaises(ValueError): bridge.checked_path('relative-key', True)
    def test_untrusted_hosts_or_remote_shell_arguments_rejected(self):
        for extra in (['--host', '-evil'], ['--host-key-alias', 'host;touch /bad'],
                      ['--remote-helper', '/tmp/unreviewed.py'], ['--ready-timeout', '999']):
            with patch('sys.stderr', io.StringIO()), self.assertRaises((ValueError, SystemExit)):
                bridge.parse_config(self.args + extra)
    def test_readiness_ssh_has_no_forward_and_calls_only_installed_helper(self):
        command = bridge.ready_command(self.config)
        self.assertNotIn('-R', command); self.assertIn('ClearAllForwardings=yes', command)
        self.assertEqual(command[-1], '/usr/bin/python2.7 /usr/local/lib/skydeck-preview/bridge_ready.py --timeout 30')
    def test_application_support_known_hosts_path_is_quoted_for_ssh_config(self):
        self.config.known_hosts='/Users/example/Library/Application Support/SkyDeck/bridge/known_hosts'
        command=bridge.forward_command(self.config)
        self.assertIn('UserKnownHostsFile="/Users/example/Library/Application Support/SkyDeck/bridge/known_hosts"',command)
    def test_confirmed_connection_keeps_primary_until_stop_then_reaps_both(self):
        stop = threading.Event(); primary, helper = Process(), Process(0); calls = []
        clock = Clock(lambda now: stop.set() if now >= 2 else None)
        def popen(command, **kwargs):
            calls.append(command)
            self.assertEqual(kwargs['stdin'], subprocess.DEVNULL); self.assertTrue(kwargs['close_fds'])
            return primary if '-N' in command else helper
        runner = bridge.Bridge(self.config, popen, clock, stop, clock.wait, lambda unused: None)
        self.assertTrue(runner.one_connection()); self.assertEqual(len(calls), 2)
        self.assertEqual(primary.terminated, 1); self.assertGreater(helper.waited, 0)
        self.assertIsNone(runner.primary); self.assertIsNone(runner.readiness)
    def test_failed_primary_never_starts_readiness(self):
        primary = Process(255); calls = []; clock = Clock()
        def popen(command, **kwargs): calls.append(command); return primary
        runner = bridge.Bridge(self.config, popen, clock, wait=clock.wait)
        self.assertFalse(runner.one_connection()); self.assertEqual(len(calls), 1); self.assertGreater(primary.waited, 0)
    def test_hung_readiness_is_bounded_and_reaped(self):
        primary, helper, clock = Process(), Process(), Clock()
        runner = bridge.Bridge(self.config, lambda *args, **kwargs: helper, clock, wait=clock.wait)
        runner.primary = primary
        self.assertFalse(runner.check_ready()); self.assertLess(clock.now, 46)
        self.assertEqual(helper.terminated, 1); self.assertGreater(helper.waited, 0)
    def test_primary_drop_cancels_inflight_readiness(self):
        primary, helper = Process(), Process()
        clock = Clock(lambda now: setattr(primary, 'code', 255) if now >= .4 else None)
        runner = bridge.Bridge(self.config, lambda *args, **kwargs: helper, clock, wait=clock.wait)
        runner.primary = primary
        self.assertFalse(runner.check_ready()); self.assertLess(clock.now, 1); self.assertEqual(helper.terminated, 1)
    def test_readiness_retries_bounded_per_connection(self):
        primary, helpers, clock = Process(), [], Clock()
        def popen(command, **kwargs):
            if '-N' in command: return primary
            helper = Process(1); helpers.append(helper); return helper
        runner = bridge.Bridge(self.config, popen, clock, wait=clock.wait)
        self.assertFalse(runner.one_connection()); self.assertEqual(len(helpers), 3)
        self.assertEqual(primary.terminated, 1); self.assertTrue(all(item.waited for item in helpers))
    def test_reconnect_backoff_is_bounded(self):
        clock = Clock(); runner = bridge.Bridge(self.config, clock=clock, wait=clock.wait)
        with patch.object(runner, 'one_connection', return_value=False) as attempt:
            runner.run(max_cycles=7)
        self.assertEqual(attempt.call_count, 7); self.assertEqual(clock.delays, [5, 10, 20, 40, 60, 60])
    def test_explicit_fallback_preserves_same_pin_and_prefers_name_on_reconnect(self):
        self.config.host='skybox.local';self.config.fallback_host='192.0.2.10'
        clock=Clock();runner=bridge.Bridge(self.config,clock=clock,wait=clock.wait)
        with patch.object(runner,'one_connection',side_effect=[False,True,False]) as attempt:
            runner.run(max_cycles=3)
        self.assertEqual([item.args[0] for item in attempt.call_args_list],['skybox.local','192.0.2.10','skybox.local'])
        self.assertEqual(clock.delays,[1,5])
        named=bridge.forward_command(self.config,'skybox.local');fallback=bridge.forward_command(self.config,'192.0.2.10')
        self.assertEqual(named[:-1],fallback[:-1]);self.assertIn('HostKeyAlias=skydeck-tv',fallback)
        self.assertIn('StrictHostKeyChecking=yes',fallback)
    def test_ready_command_uses_the_same_selected_fallback_address(self):
        self.config.host='skybox.local';self.config.fallback_host='192.0.2.10'
        ready_child=Process(0);runner=bridge.Bridge(self.config,lambda *a,**k:ready_child)
        runner.primary=Process();runner.active_host='192.0.2.10'
        with patch.object(runner,'spawn',return_value=ready_child) as spawn:
            self.assertTrue(runner.check_ready())
        self.assertEqual(spawn.call_args.args[0][-2],'pi@192.0.2.10')
        with self.assertRaises(ValueError):bridge.parse_config(self.args+['--fallback-host','bad;command'])
    def test_unresponsive_child_is_killed_and_reaped(self):
        child = Process(stubborn=True); bridge.stop_process(child)
        self.assertEqual((child.terminated, child.killed), (1, 1)); self.assertGreaterEqual(child.waited, 2)
    def test_template_is_uninstalled_and_contains_paths_not_secrets(self):
        with (HERE / 'com.skydeck.tv-bridge.plist.example').open('rb') as handle: value = plistlib.load(handle)
        self.assertTrue(value['KeepAlive']); self.assertTrue(value['RunAtLoad']); self.assertEqual(value['ThrottleInterval'], 30)
        self.assertEqual(value['ProgramArguments'][0], '/usr/bin/python3')
        self.assertIn('__PRIVATE_STATE_DIR__/tv-bridge-ed25519', value['ProgramArguments'])
        self.assertNotIn('BEGIN OPENSSH', repr(value))


class Response:
    def __init__(self, value=None, code=200, url=ready.HEALTH, body=None):
        self.body = body if body is not None else json.dumps(value if value is not None else {'service': 'sky-deck', 'status': 'ok'}).encode()
        self.code, self.url, self.closed = code, url, False
    def getcode(self): return self.code
    def geturl(self): return self.url
    def read(self, limit): return self.body[:limit]
    def close(self): self.closed = True


class PiReadinessTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name); self.proc = self.root / 'proc'; self.proc.mkdir()
        self.profile = self.root / 'chromium'; self.profile.mkdir(mode=0o700)
        self.pid = self.proc / '123'; self.pid.mkdir(); (self.pid / 'exe').symlink_to('/usr/lib/chromium-browser/chromium-browser')
        (self.pid / 'status').write_text('PPid:\t1\n')
        self.renderer = self.proc / '124'; self.renderer.mkdir()
        (self.renderer / 'exe').symlink_to('/usr/lib/chromium-browser/chromium-browser')
        (self.renderer / 'cmdline').write_bytes(b'/usr/lib/chromium-browser/chromium-browser\0--type=renderer\0')
        (self.renderer / 'status').write_text('PPid:\t123\n')
        self.args = ['/usr/lib/chromium-browser/chromium-browser', '--kiosk', '--user-data-dir=' + str(self.profile),
                     'http://127.0.0.1:8765/sky-deck-demo.html?legacy=1&view=aircraft']
        self.write_args(self.args)
        self.returning = self.root / 'returning'; self.confirmed = self.root / 'confirmed'
        self.addCleanup(patch.stopall)
        patch.object(ready, 'RETURNING', str(self.returning)).start()
        patch.object(ready, 'CONFIRMED', str(self.confirmed)).start()
    def write_args(self, args): (self.pid / 'cmdline').write_bytes(b'\0'.join(value.encode() for value in args) + b'\0')
    def kiosk(self): return ready.has_kiosk(os.getuid(), str(self.proc), str(self.profile))
    def test_actual_owned_main_kiosk_profile_required(self):
        self.assertTrue(self.kiosk())
        for args in (self.args + ['--type=renderer'], self.args + ['--type', 'gpu-process'],
                     [value for value in self.args if value != '--kiosk'],
                     [value.replace(str(self.profile), '/other/profile') for value in self.args],
                     [value.replace('127.0.0.1:8765', 'example.com:8765') for value in self.args],
                     [value.replace('legacy=1&view=aircraft', 'legacy=1&view=aircraft&demo=flights&extra=1') for value in self.args],
                     [value.replace('legacy=1&view=aircraft', 'legacy=1&view=weather') for value in self.args],
                     [value.replace('legacy=1&view=aircraft', 'legacy=1&view=aircraft&legacy=1') for value in self.args],
                     self.args + ['--user-data-dir=/other/profile']):
            self.write_args(args); self.assertFalse(self.kiosk())
    def test_different_owner_executable_and_fake_pid_symlinks_rejected(self):
        self.assertFalse(ready.has_kiosk(os.getuid() + 1, str(self.proc), str(self.profile)))
        (self.pid / 'exe').unlink(); (self.pid / 'exe').symlink_to('/usr/bin/python2.7')
        self.assertFalse(self.kiosk())
        (self.pid / 'exe').unlink(); (self.pid / 'exe').symlink_to('/usr/lib/chromium-browser/chromium-browser')
        moved = self.root / 'elsewhere'; self.pid.rename(moved); self.pid.symlink_to(moved)
        self.assertFalse(self.kiosk())
    def test_chromium60_flattened_process_title_still_requires_real_kiosk(self):
        self.write_args([' '.join(self.args)])
        self.assertTrue(self.kiosk())
        self.write_args([' '.join(self.args + ['--type=renderer'])])
        self.assertFalse(self.kiosk())
        self.write_args([' '.join(self.args).replace('legacy=1&view=aircraft', 'legacy=1&view=aircraft&demo=flights')])
        self.assertTrue(self.kiosk())
        self.write_args([' '.join(self.args).replace('legacy=1&view=aircraft', 'legacy=1&view=aircraft&demo=flights&extra=1')])
        self.assertFalse(self.kiosk())
        self.write_args(['unrelated-program ' + ' '.join(self.args[1:])])
        self.assertFalse(self.kiosk())
    def test_only_two_canonical_live_or_demo_urls_are_recognized(self):
        self.assertTrue(ready.page_argument(ready.LIVE_URL))
        self.assertTrue(ready.page_argument(ready.DEMO_URL))
        for value in (ready.DEMO_URL+'&demo=flights',ready.DEMO_URL+'&view=aircraft',
                      ready.LIVE_URL+'&other=1',ready.LIVE_URL+'&demo=other',
                      ready.LIVE_URL.replace('legacy=1&view=aircraft','view=aircraft&legacy=1'),
                      ready.DEMO_URL+'#extra',ready.DEMO_URL.replace('127.0.0.1','example.com')):
            self.assertFalse(ready.page_argument(value))
        self.write_args(self.args[:-1]+[ready.DEMO_URL]);self.assertTrue(self.kiosk())
        self.write_args(self.args+[ready.DEMO_URL]);self.assertFalse(self.kiosk())
        self.write_args(self.args+['http://example.com/']);self.assertFalse(self.kiosk())
        self.write_args(self.args+['HTTPS://example.com/']);self.assertFalse(self.kiosk())
        self.write_args(self.args+['chrome://newtab/']);self.assertFalse(self.kiosk())
    def test_profile_directory_must_be_owned_and_not_writable_by_others(self):
        self.assertTrue(ready.profile_safe(str(self.profile), os.getuid()))
        self.profile.chmod(0o777); self.assertFalse(ready.profile_safe(str(self.profile), os.getuid()))
        self.profile.chmod(0o700); link = self.root / 'profile-alias'; link.symlink_to(self.profile)
        self.assertFalse(ready.profile_safe(str(link), os.getuid()))
    def test_profile_lock_dialog_without_renderer_never_confirms(self):
        self.renderer.rename(self.root/'renderer-removed')
        self.assertFalse(self.kiosk())
        touched=[]
        self.assertFalse(ready.confirm_once(os.getuid(),str(self.proc),str(self.profile),lambda:True,lambda:touched.append(True) or True))
        self.assertFalse(touched)
    def test_renderer_must_descend_from_this_dedicated_main(self):
        (self.renderer/'status').write_text('PPid:\t999\n')
        other=self.proc/'999';other.mkdir();(other/'status').write_text('PPid:\t1\n')
        self.assertFalse(self.kiosk())
        zygote=self.proc/'125';zygote.mkdir();(zygote/'status').write_text('PPid:\t123\n')
        (self.renderer/'status').write_text('PPid:\t125\n')
        self.assertTrue(self.kiosk())
        (self.renderer/'exe').unlink();(self.renderer/'exe').symlink_to('/usr/bin/python2.7')
        self.assertFalse(self.kiosk())
    def test_health_is_exact_loopback_200_and_expected_service(self):
        for response, expected in ((Response(), True), (Response(code=503), False),
                                   (Response(url='http://example.com/api/health'), False),
                                   (Response({'service': 'other', 'status': 'ok'}), False),
                                   (Response(body=b'not JSON'), False), (Response(body=b'x' * 9000), False)):
            class Opener:
                def open(inner, request, timeout):
                    self.assertEqual(request.full_url, ready.HEALTH); self.assertEqual(timeout, 1)
                    return response
            self.assertEqual(ready.health_ok(Opener()), expected); self.assertTrue(response.closed)
        self.assertIsNone(ready.NoRedirect().redirect_request(None, None, None, None, None, None))
    def test_confirmation_requires_health_and_browser_before_touch(self):
        touched = []
        def touch(): touched.append(True); return True
        self.assertFalse(ready.confirm_once(os.getuid(), str(self.proc), str(self.profile), lambda: False, touch))
        self.assertFalse(touched)
        self.assertTrue(ready.confirm_once(os.getuid(), str(self.proc), str(self.profile), lambda: True, touch))
        self.assertEqual(len(touched), 1)
        self.write_args(self.args + ['--type=renderer'])
        self.assertFalse(ready.confirm_once(os.getuid(), str(self.proc), str(self.profile), lambda: True, touch))
        self.assertEqual(len(touched), 1)
    def test_returning_marker_prevents_confirmation(self):
        self.returning.write_text('')
        with patch.object(ready, 'has_kiosk', side_effect=AssertionError('No confirmation during fallback')):
            self.assertFalse(ready.confirm_once(os.getuid()))
        self.assertFalse(ready.touch_marker(popen=lambda *args, **kwargs: self.fail('No sudo during fallback')))
    def test_touch_uses_fixed_noninteractive_sudo_command_and_reaps(self):
        child, calls = Process(0), []
        def popen(command, **kwargs): calls.append(command); return child
        with patch.object(ready, 'marker_confirmed', return_value=True):
            self.assertTrue(ready.touch_marker(popen=popen))
        self.assertEqual(calls, [['/usr/bin/sudo', '-n', '/usr/bin/touch', str(self.confirmed)]])
        self.assertEqual(child.waited, 1)
    def test_hung_touch_is_bounded_killed_and_reaped(self):
        child, clock = Process(stubborn=True), Clock()
        with patch.object(ready, 'monotonic', clock), patch.object(ready.time, 'sleep', clock.wait):
            self.assertFalse(ready.touch_marker(lambda *args, **kwargs: child, clock, clock.wait))
        self.assertLess(clock.now, 4.2); self.assertEqual(child.killed, 1); self.assertGreater(child.waited, 0)
    def test_touch_resolver_is_allowlisted_root_owned_executable_only(self):
        safe = types.SimpleNamespace(st_mode=stat.S_IFREG | 0o755, st_uid=0)
        with patch.object(ready.os, 'stat', side_effect=[FileNotFoundError(), safe]) as inspect, patch.object(ready.os, 'access', return_value=True):
            self.assertEqual(ready.touch_executable(), '/bin/touch')
            self.assertEqual([item.args[0] for item in inspect.call_args_list], ['/usr/bin/touch', '/bin/touch'])
        for mode, owner in ((0o777, 0), (0o755, os.getuid() or 1000), (0o644, 0)):
            item = types.SimpleNamespace(st_mode=stat.S_IFREG | mode, st_uid=owner)
            with patch.object(ready.os, 'stat', return_value=item), patch.object(ready.os, 'access', return_value=bool(mode & 0o111)):
                self.assertIsNone(ready.touch_executable())
    def test_confirmation_marker_symlink_and_nonroot_owner_rejected(self):
        marker = self.root / 'marker'; marker.write_text('')
        foreign = types.SimpleNamespace(st_mode=stat.S_IFREG | 0o644, st_uid=1000)
        with patch.object(ready.os, 'lstat', return_value=foreign):
            self.assertFalse(ready.marker_confirmed(str(marker)))
        link = self.root / 'marker-link'; link.symlink_to(marker)
        self.assertFalse(ready.marker_confirmed(str(link)))
        safe = types.SimpleNamespace(st_mode=stat.S_IFREG | 0o644, st_uid=0)
        with patch.object(ready.os, 'lstat', return_value=safe): self.assertTrue(ready.marker_confirmed(str(marker)))
    def test_wait_timeout_and_frozen_clock_have_fixed_bound(self):
        clock, count = Clock(), []
        self.assertFalse(ready.wait_for_ready(1, lambda: count.append(1) or False, clock, clock.wait))
        self.assertLessEqual(len(count), 5); self.assertEqual(clock.now, 1)
        count = []
        self.assertFalse(ready.wait_for_ready(1, lambda: count.append(1) or False, lambda: 0, lambda unused: None))
        self.assertEqual(len(count), 5)
    def test_helper_accepts_python2_grammar(self):
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', PendingDeprecationWarning)
            from lib2to3.refactor import RefactoringTool
            RefactoringTool([]).refactor_string((HERE / 'payload/bridge_ready.py').read_text(), 'bridge_ready.py')


if __name__ == '__main__': unittest.main()
