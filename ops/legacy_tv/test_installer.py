#!/usr/bin/env python3
"""Offline fixture tests. Never mounts, SSHs, reboots or reads real credentials."""
import copy
import contextlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import struct
import tempfile
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


installer = load('preview_installer', HERE / 'install_preview.py')
guard = load('preview_guard', HERE / 'payload/guard.py')
gamecheck = load('preview_gamecheck', HERE / 'payload/check_no_game.py')
ssh_warning = load('preview_ssh_warning', HERE / 'payload/ssh_warning.py')


class Fixture(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix='skydeck-fixture-'))
        self.raspbian, self.recalbox = self.folder / 'raspbian', self.folder / 'recalbox'
        self.raspbian.mkdir()
        self.recalbox.mkdir()
        self.roots = {'raspbian': str(self.raspbian), 'recalbox': str(self.recalbox)}
        self.put('etc/os-release', 'ID=raspbian\nVERSION_ID="9"\n')
        self.put('etc/fstab', '/dev/mmcblk0p6 /boot vfat defaults 0 2\n/dev/mmcblk0p7 / ext4 defaults,noatime 0 1\n')
        self.put('etc/passwd', 'pi:x:1000:1000:Existing account:/home/pi:/bin/bash\n')
        self.put('etc/sudoers.d/010_pi-nopasswd', 'pi ALL=(ALL) NOPASSWD: ALL\n')
        self.put('etc/lightdm/lightdm.conf', '[Seat:*]\nautologin-user=pi\n')
        self.put('etc/xdg/lxsession/LXDE-pi/autostart', '@lxpanel --profile LXDE-pi\n@existing-app\n')
        self.put('home/pi/.config/autostart/existing.desktop', '[Desktop Entry]\nName=Existing\n')
        self.put('lib/systemd/system/ssh.service', '[Unit]\nDescription=Existing SSH\n')
        self.put('usr/bin/python2.7', 'fixture, never executed')
        self.put('usr/bin/chromium-browser', 'fixture, never executed')
        (self.raspbian / 'etc/ssh').mkdir()
        (self.raspbian / 'sbin').mkdir()
        (self.raspbian / 'sbin/reboot').symlink_to('/bin/systemctl')
        keygen = self.raspbian / 'etc/systemd/system/multi-user.target.wants/regenerate_ssh_host_keys.service'
        keygen.parent.mkdir(parents=True)
        keygen.symlink_to('/lib/systemd/system/regenerate_ssh_host_keys.service')
        self.stock = b'<?xml version="1.0"?>\n<systemList>\n<!--keep comment-->\n<system><name>nes</name><command>existing %ROM%</command></system>\n</systemList>\n'
        self.put(installer.STOCK_CFG, self.stock, self.recalbox)
        self.put('recalbox/share/roms/nes/original.nes', b'original ROM data', self.recalbox)
        self.put('recalbox/share/roms/nes/gamelist.xml', '<gameList><game><path>original.nes</path></game></gameList>', self.recalbox)
        self.put('recalbox/share/saves/nes/original.srm', b'original save', self.recalbox)
        self.backup = self.folder / 'backup'

    def tearDown(self):
        shutil.rmtree(str(self.folder))

    def put(self, relative, content, root=None):
        path = (root or self.raspbian) / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())
        return path

    def plan(self):
        return installer.build_plan(self.roots)

    def local_plan(self):
        plan = copy.deepcopy(self.plan())
        # Production owner choices are asserted separately; fixtures use this Mac user's UID.
        for item in plan:
            item['uid'], item['gid'] = os.getuid(), os.getgid()
        return plan

    def contents(self):
        result = {}
        for name, root in [('raspbian', self.raspbian), ('recalbox', self.recalbox)]:
            for path in root.rglob('*'):
                key = name + '/' + str(path.relative_to(root))
                if path.is_symlink():
                    result[key] = ('link', os.readlink(str(path)))
                elif path.is_file():
                    result[key] = ('file', path.read_bytes(), path.stat().st_mode & 0o777)
        return result

    def test_preview_is_read_only_and_preserves_every_old_system(self):
        before = self.contents()
        plan = self.plan()
        self.assertEqual(before, self.contents())
        config = next(item['data'] for item in plan if item['relative'] == installer.USER_CFG)
        self.assertIn(self.stock.split(b'</systemList>')[0], config)
        self.assertIn(b'<name>skydeck-preview</name>', config)
        self.assertEqual(1000, next(item['uid'] for item in plan if item['relative'].endswith('.desktop')))
        self.assertFalse(any('sudoers' in item['relative'] or 'passwd' in item['relative'] for item in plan))

    def test_stock_os_release_symlink_is_read_only_and_stays_inside_inactive_root(self):
        release = self.raspbian / 'etc/os-release'
        content = release.read_bytes()
        release.unlink()
        self.put('usr/lib/os-release', content)
        release.symlink_to('../usr/lib/os-release')
        before = self.contents()
        self.assertTrue(self.plan())
        self.assertEqual(before, self.contents())
        self.assertEqual('../usr/lib/os-release', os.readlink(str(release)))

    def test_other_os_release_link_is_rejected_without_following_it(self):
        release = self.raspbian / 'etc/os-release'
        release.unlink()
        release.symlink_to('/etc/os-release')
        with self.assertRaisesRegex(RuntimeError, 'Unrecognized os-release link'):
            self.plan()

    def test_stock_os_release_destination_cannot_be_another_symlink(self):
        release = self.raspbian / 'etc/os-release'
        release.unlink()
        release.symlink_to('../usr/lib/os-release')
        target = self.raspbian / 'usr/lib/os-release'
        target.parent.mkdir(parents=True, exist_ok=True)
        target.symlink_to('/etc/os-release')
        with self.assertRaisesRegex(RuntimeError, 'symlink'):
            self.plan()

    def test_apply_and_exact_rollback_preserve_games_saves_autostart_and_account(self):
        self.put(installer.USER_CFG, self.stock, self.recalbox)
        before = self.contents()
        manifest = installer.apply_plan(self.roots, self.local_plan(), str(self.backup))
        self.assertEqual('installed', manifest['status'])
        self.assertTrue((self.backup / 'rollback.sh').exists())
        self.assertTrue((self.backup / 'check_no_game.py').exists())
        self.assertTrue((self.raspbian / 'usr/local/lib/skydeck-preview/bridge_ready.py').is_file(),
                        'A fresh installation must include the helper invoked by the Mac bridge')
        self.assertTrue((self.raspbian / 'etc/systemd/system/multi-user.target.wants/ssh.service').is_symlink())
        installer.validate_rollback(self.roots, manifest, str(self.backup))
        self.assertEqual([], installer.restore_all(self.roots, manifest, str(self.backup)))
        self.assertEqual(before, self.contents())

    def test_new_directories_ignore_restrictive_umask_and_inherited_sgid(self):
        parent = self.raspbian / 'usr/local/lib'
        parent.mkdir(parents=True)
        parent.chmod(0o2775)
        inherited_parent_mode = parent.stat().st_mode & 0o7777
        plan = self.local_plan()
        previous = os.umask(0o077)
        try:
            installer.apply_plan(self.roots, plan, str(self.backup))
        finally:
            os.umask(previous)
        created = parent / 'skydeck-preview'
        self.assertEqual(0o755, created.stat().st_mode & 0o7777,
                         'pi needs traversal even with SSH umask077 and a SGID parent')
        self.assertEqual(inherited_parent_mode, parent.stat().st_mode & 0o7777,
                         'existing directory mode/SGID remains untouched')

    def test_failure_rolls_back_even_when_a_file_was_just_renamed(self):
        before = self.contents()
        for count in (1, 4, 9):
            backup = self.folder / ('failure-' + str(count))
            with self.assertRaisesRegex(RuntimeError, 'Injected fixture failure'):
                installer.apply_plan(self.roots, self.local_plan(), str(backup), fail_after=count)
            manifest = json.loads((backup / 'manifest.json').read_text())
            self.assertEqual('rolled-back', manifest['status'])
            self.assertEqual([], manifest['rollbackErrors'])
            self.assertEqual(before, self.contents())

    def test_conflicting_owned_filename_aborts_before_any_write(self):
        self.put('usr/local/lib/skydeck-preview/guard.py', 'unrelated existing content')
        before = self.contents()
        with self.assertRaisesRegex(RuntimeError, 'already exists'):
            self.plan()
        self.assertEqual(before, self.contents())

    def test_symlink_parent_cannot_escape_fixture(self):
        (self.raspbian / 'usr/local').mkdir()
        (self.raspbian / 'usr/local/lib').symlink_to(self.folder)
        before = self.contents()
        with self.assertRaisesRegex(RuntimeError, 'symlink'):
            self.plan()
        self.assertEqual(before, self.contents())

    def test_changed_installed_file_blocks_rollback(self):
        manifest = installer.apply_plan(self.roots, self.local_plan(), str(self.backup))
        self.put('usr/local/lib/skydeck-preview/guard.py', 'later user change')
        before = self.contents()
        with self.assertRaisesRegex(RuntimeError, 'Changed since installation'):
            installer.validate_rollback(self.roots, manifest, str(self.backup))
        self.assertEqual(before, self.contents())

    def test_corrupt_backup_blocks_rollback_without_partial_changes(self):
        self.put(installer.USER_CFG, self.stock, self.recalbox)
        manifest = installer.apply_plan(self.roots, self.local_plan(), str(self.backup))
        original = next(change['before']['backup'] for change in manifest['changes'] if change['before']['kind'] == 'file')
        (self.backup / original).write_bytes(b'bad backup')
        before = self.contents()
        with self.assertRaisesRegex(RuntimeError, 'checksum mismatch'):
            installer.validate_rollback(self.roots, manifest, str(self.backup))
        self.assertEqual(before, self.contents())

    def test_missing_stock_sudo_policy_is_not_expanded(self):
        self.put('etc/sudoers.d/010_pi-nopasswd', '# no permission\n')
        with self.assertRaisesRegex(RuntimeError, 'will not be expanded'):
            self.plan()

    def test_ssh_keys_absent_requires_existing_stock_generator(self):
        (self.raspbian / 'etc/systemd/system/multi-user.target.wants/regenerate_ssh_host_keys.service').unlink()
        with self.assertRaisesRegex(RuntimeError, 'key-generation'):
            self.plan()

    def test_masked_ssh_is_not_unmasked(self):
        (self.raspbian / 'etc/systemd/system/ssh.service').symlink_to('/dev/null')
        with self.assertRaisesRegex(RuntimeError, 'masked'):
            self.plan()

    def test_wrong_partition_identity_is_rejected(self):
        self.put('etc/fstab', '/dev/mmcblk0p9 / ext4 defaults 0 1\n')
        with self.assertRaisesRegex(RuntimeError, 'partitions6/7'):
            self.plan()


class GuardTests(unittest.TestCase):
    def event(self, number, value=1, kind=1):
        return struct.pack('IhBB', 0, value, kind, number)

    def test_boot_preflight_accepts_the_existing_noobs_root_without_writes(self):
        installer.validate_boot(b'root=/dev/mmcblk0p7 rootwait splash', b'# Stock config\ndtparam=audio=on\n')

    def test_boot_preflight_rejects_resizer_otp_and_unreviewed_include(self):
        for cmdline, config in [(b'root=/dev/mmcblk0p7 init=/usr/lib/raspi-config/init_resize.sh', b''),
                                (b'root=/dev/mmcblk0p9', b''),
                                (b'root=/dev/mmcblk0p7', b'program_usb_boot_mode=1'),
                                (b'root=/dev/mmcblk0p7', b'include unknown.txt')]:
            with self.assertRaises(RuntimeError):
                installer.validate_boot(cmdline, config)

    def test_chord_needs_all_four_buttons_for_three_continuous_seconds(self):
        state = guard.Buttons()
        for button in (4, 5, 6):
            self.assertFalse(state.event(self.event(button), 10))
        self.assertFalse(state.ready(30))
        self.assertFalse(state.event(self.event(7), 30))
        self.assertFalse(state.ready(32.999))
        self.assertTrue(state.ready(33))
        self.assertFalse(state.event(self.event(4, 0), 33.1))
        self.assertFalse(state.event(self.event(4), 40))
        self.assertFalse(state.ready(42.99))
        self.assertTrue(state.ready(43))

    def test_normal_buttons_and_axes_never_trigger_return(self):
        state = guard.Buttons()
        for button in (0, 1, 2, 3, 6, 7):
            self.assertFalse(state.event(self.event(button), 0))
        self.assertFalse(state.event(self.event(4, 32767, 2), 50))
        self.assertFalse(state.ready(500))

    def test_four_minute_fallback_only_stops_after_explicit_confirmation(self):
        with patch.object(guard, 'confirmed', return_value=False):
            self.assertFalse(guard.fallback_due(239.999))
            self.assertTrue(guard.fallback_due(240))
            self.assertTrue(guard.fallback_due(10000))
        with patch.object(guard, 'confirmed', return_value=True):
            self.assertFalse(guard.fallback_due(240))
            self.assertFalse(guard.fallback_due(10000))

    def test_return_uses_clean_systemd_partition_argument_and_failed_request_retries(self):
        with tempfile.TemporaryDirectory() as folder:
            marker = str(Path(folder) / 'returning')
            with patch.object(guard, 'RETURNING', marker), patch.object(guard.os.path, 'isfile', return_value=False), patch.object(guard.subprocess, 'call', side_effect=[0, 1]) as call:
                self.assertFalse(guard.return_to_games('fixture'))
                self.assertEqual([['/bin/sync'], ['/sbin/reboot', '8']], [c.args[0] for c in call.call_args_list])
                self.assertFalse(Path(marker).exists(), 'failed requests remain retryable')

    def test_interrupted_return_marker_cannot_disable_recovery(self):
        with tempfile.TemporaryDirectory() as folder:
            marker = Path(folder) / 'returning'
            marker.touch()
            with patch.object(guard, 'RETURNING', str(marker)), patch.object(guard.os.path, 'isfile', return_value=False), patch.object(guard.subprocess, 'call', return_value=0) as call:
                self.assertTrue(guard.return_to_games('fixture stale marker'))
                self.assertEqual(['/sbin/reboot', '8'], call.call_args.args[0])

    def test_only_the_inspected_buffalo_usb_identity_is_watched(self):
        with tempfile.TemporaryDirectory() as folder:
            for name, vendor, product in [('js0', '0583', '2060'), ('js1', '045e', '028e')]:
                base = Path(folder) / name / 'device/id'
                base.mkdir(parents=True)
                (base / 'vendor').write_text(vendor)
                (base / 'product').write_text(product)
            self.assertEqual(['/dev/input/js0'], guard.buffalo_nodes(folder))

    def test_no_game_guard_distinguishes_es_from_core_and_launcher(self):
        with tempfile.TemporaryDirectory() as folder:
            for pid, comm, args in [('1', 'emulationstation', b'/usr/bin/emulationstation\0'),
                                    ('2', 'retroarch', b'/usr/bin/retroarch\0'),
                                    ('3', 'python', b'python\0/usr/lib/emulatorlauncher.pyc\0')]:
                base = Path(folder) / pid
                base.mkdir()
                (base / 'comm').write_text(comm)
                (base / 'cmdline').write_bytes(args)
            self.assertEqual(['2:retroarch', '3:python'], sorted(gamecheck.active_games(folder)))


class SSHWarningTests(unittest.TestCase):
    SECURE = b'port 22\npasswordauthentication no\nchallengeresponseauthentication no\n'

    @contextlib.contextmanager
    def marker(self, owner=0):
        with tempfile.TemporaryDirectory() as folder:
            marker = Path(folder) / 'sshwarn'
            marker.write_text('stock warning')
            original_lstat = os.lstat

            def root_lstat(path):
                value = original_lstat(path)
                return types.SimpleNamespace(st_mode=value.st_mode, st_uid=owner,
                                             st_dev=value.st_dev, st_ino=value.st_ino)

            with patch.object(ssh_warning.os, 'geteuid', return_value=0), patch.object(ssh_warning.os, 'lstat', side_effect=root_lstat):
                yield marker

    def test_secure_effective_configuration_clears_only_the_marker(self):
        with self.marker() as marker:
            result = ssh_warning.clear_if_secure(str(marker), lambda: (0, self.SECURE))
            self.assertTrue(result['cleared'])
            self.assertFalse(marker.exists())

    def test_enabled_missing_ambiguous_or_malformed_auth_never_clears_warning(self):
        for output in [b'passwordauthentication yes\nchallengeresponseauthentication no',
                       b'passwordauthentication no\nchallengeresponseauthentication yes',
                       b'passwordauthentication no',
                       self.SECURE + b'passwordauthentication yes\n', None, b'']:
            with self.marker() as marker:
                self.assertFalse(ssh_warning.clear_if_secure(str(marker), lambda: (0, output))['cleared'])
                self.assertEqual('stock warning', marker.read_text())

    def test_sshd_failure_and_exception_preserve_warning(self):
        with self.marker() as marker:
            self.assertFalse(ssh_warning.clear_if_secure(str(marker), lambda: (1, self.SECURE))['cleared'])
            def failed():
                raise OSError('fixture')
            self.assertFalse(ssh_warning.clear_if_secure(str(marker), failed)['cleared'])
            self.assertTrue(marker.exists())

    def test_absent_marker_does_not_probe_sshd(self):
        with self.marker() as marker:
            marker.unlink()
            with patch.object(ssh_warning, 'probe_sshd') as probe:
                result = ssh_warning.clear_if_secure(str(marker), probe)
                self.assertEqual('marker-absent', result['reason'])
                probe.assert_not_called()

    def test_foreign_owned_or_symlink_marker_is_preserved(self):
        with self.marker(owner=1234) as marker:
            self.assertEqual('non-stock-marker', ssh_warning.clear_if_secure(str(marker), lambda: (0, self.SECURE))['reason'])
            self.assertTrue(marker.exists())
        with self.marker() as marker:
            other = marker.parent / 'other'
            other.write_text('unrelated')
            marker.unlink()
            marker.symlink_to(other)
            self.assertFalse(ssh_warning.clear_if_secure(str(marker), lambda: (0, self.SECURE))['cleared'])
            self.assertTrue(marker.is_symlink())
            self.assertEqual('unrelated', other.read_text())

    def test_replaced_marker_is_not_deleted(self):
        with self.marker() as marker:
            def replace():
                replacement = marker.parent / 'new-warning'
                replacement.write_text('new warning')
                replacement.replace(marker)
                return 0, self.SECURE
            self.assertEqual('marker-changed', ssh_warning.clear_if_secure(str(marker), replace)['reason'])
            self.assertEqual('new warning', marker.read_text())

    def test_non_root_cannot_clear_anything(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(ssh_warning.os, 'geteuid', return_value=1000):
            marker = Path(folder) / 'sshwarn'
            marker.write_text('warning')
            self.assertEqual('root-required', ssh_warning.clear_if_secure(str(marker), lambda: (0, self.SECURE))['reason'])
            self.assertTrue(marker.exists())

    def test_sshd_probe_uses_the_fixed_command_and_has_a_bounded_timeout(self):
        process = unittest.mock.Mock()
        process.poll.return_value = None
        process.communicate.return_value = (b'', b'')
        with patch.object(ssh_warning.subprocess, 'Popen', return_value=process) as popen, patch.object(ssh_warning.time, 'sleep'):
            self.assertEqual((124, b''), ssh_warning.probe_sshd())
            self.assertEqual(['/usr/sbin/sshd', '-T'], popen.call_args.args[0])
            process.kill.assert_called_once_with()
            self.assertEqual(30, process.poll.call_count)


if __name__ == '__main__':
    unittest.main()
