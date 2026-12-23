#!/usr/bin/python
"""Review-first, file-only temporary preview installer for this inspected NOOBS card.

Python2.7 compatible. Default is read-only preview. No reboot, OTP, partitioning,
credentials, firmware, NOOBS defaults, existing games or autostart changes.
"""
from __future__ import print_function
import argparse
import contextlib
import datetime
import hashlib
import json
import os
import pipes
import shutil
import stat
import subprocess
import sys
import tempfile
import uuid
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
PAYLOAD = os.path.join(HERE, 'payload')
DEVICE = '/dev/mmcblk0p7'
BACKUPS = '/recalbox/share/system/skydeck-preview-backups'
USER_CFG = 'recalbox/share/system/.emulationstation/es_systems.cfg'
STOCK_CFG = 'recalbox/share_init/system/.emulationstation/es_systems.cfg'
SYSTEM_NAME = 'skydeck-preview'


def read_bytes(path):
    with open(path, 'rb') as handle:
        return handle.read()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def safe_path(root, relative, final_link=False):
    if not isinstance(relative, str):
        relative = relative.encode('utf-8') if sys.version_info[0] == 2 else str(relative)
    parts = relative.split('/')
    if relative.startswith('/') or any(part in ('', '.', '..') for part in parts):
        raise RuntimeError('Unsafe relative path: ' + relative)
    current = os.path.abspath(root)
    for index, part in enumerate(parts):
        current = os.path.join(current, part)
        if os.path.islink(current) and not (final_link and index == len(parts) - 1):
            raise RuntimeError('Refusing symlink path: ' + current)
        if index < len(parts) - 1 and os.path.lexists(current) and not os.path.isdir(current):
            raise RuntimeError('Parent is not a directory: ' + current)
    return current


def read_stock_os_release(root):
    """Permit only the inspected Debian stock link, solely for prerequisite reads."""
    path = safe_path(root, 'etc/os-release', final_link=True)
    if os.path.islink(path):
        if os.readlink(path) != '../usr/lib/os-release':
            raise RuntimeError('Unrecognized os-release link; refuse to follow it')
        # Resolve the known destination beneath the inactive root, never relative
        # to the running OS. Mutation paths retain safe_path's strict rules.
        path = safe_path(root, 'usr/lib/os-release')
    return read_bytes(path)


def snapshot(path):
    if not os.path.lexists(path):
        return {'kind': 'absent'}
    item = os.lstat(path)
    value = {'mode': stat.S_IMODE(item.st_mode), 'uid': item.st_uid,
             'gid': item.st_gid, 'mtime': item.st_mtime, 'atime': item.st_atime}
    if stat.S_ISLNK(item.st_mode):
        value.update(kind='symlink', target=os.readlink(path))
    elif stat.S_ISREG(item.st_mode):
        value.update(kind='file', sha256=digest(read_bytes(path)))
    else:
        raise RuntimeError('Refusing non-file target: ' + path)
    return value


def same_state(left, right):
    keys = ('kind', 'mode', 'uid', 'gid', 'sha256', 'target')
    if left.get('kind') == right.get('kind') == 'symlink':
        keys = ('kind', 'uid', 'gid', 'target')  # Link permissions differ on macOS; they do not gate traversal.
    return all(left.get(key) == right.get(key) for key in keys)


def fsync_dir(path):
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def atomic_file(path, data, mode=0o600, uid=None, gid=None):
    descriptor, temporary = tempfile.mkstemp(prefix='.skydeck-', dir=os.path.dirname(path))
    try:
        with os.fdopen(descriptor, 'wb') as handle:
            handle.write(data)
            handle.flush()
            os.fchmod(handle.fileno(), mode)
            if uid is not None:
                os.fchown(handle.fileno(), uid, gid)
            os.fsync(handle.fileno())
        os.rename(temporary, path)
        fsync_dir(os.path.dirname(path))
    finally:
        if os.path.lexists(temporary):
            os.unlink(temporary)


def atomic_link(path, target):
    temporary = os.path.join(os.path.dirname(path), '.skydeck-' + uuid.uuid4().hex)
    try:
        os.symlink(target, temporary)
        os.rename(temporary, path)
        fsync_dir(os.path.dirname(path))
    finally:
        if os.path.lexists(temporary):
            os.unlink(temporary)


def save_manifest(folder, value):
    data = (json.dumps(value, indent=2, sort_keys=True) + '\n').encode('utf-8')
    atomic_file(os.path.join(folder, 'manifest.json'), data)


def add_file(plan, roots, tree, relative, data, mode=0o644, uid=0, gid=0, allow_existing=False):
    path = safe_path(roots[tree], relative)
    if os.path.lexists(path) and not allow_existing:
        raise RuntimeError('Preview-owned path already exists; review/rollback first: ' + path)
    plan.append({'tree': tree, 'relative': relative, 'kind': 'file', 'data': data,
                 'mode': mode, 'uid': uid, 'gid': gid})


def add_link(plan, roots, tree, relative, target):
    path = safe_path(roots[tree], relative, final_link=True)
    if os.path.lexists(path):
        if os.path.islink(path) and os.readlink(path) == target:
            return
        raise RuntimeError('Existing service link conflicts: ' + path)
    plan.append({'tree': tree, 'relative': relative, 'kind': 'symlink', 'target': target,
                 'mode': 0o777, 'uid': 0, 'gid': 0})


def build_plan(roots, payload=PAYLOAD):
    raspbian = roots['raspbian']
    release = read_stock_os_release(raspbian).decode('ascii')
    if 'ID=raspbian' not in release or 'VERSION_ID="9"' not in release:
        raise RuntimeError('Expected the inspected Raspbian9 root')
    fstab = read_bytes(safe_path(raspbian, 'etc/fstab')).decode('ascii')
    mounts = [line.split() for line in fstab.splitlines() if line.strip() and not line.lstrip().startswith('#')]
    if not any(row[:2] == ['/dev/mmcblk0p7', '/'] for row in mounts) or not any(row[:2] == ['/dev/mmcblk0p6', '/boot'] for row in mounts):
        raise RuntimeError('Raspbian fstab is not the inspected partitions6/7')
    passwd = read_bytes(safe_path(raspbian, 'etc/passwd')).decode('utf-8')
    account = next((line.split(':') for line in passwd.splitlines() if line.startswith('pi:')), None)
    if not account or account[2:4] != ['1000', '1000'] or account[5] != '/home/pi':
        raise RuntimeError('The existing pi account differs from the inspected account')
    policy = read_bytes(safe_path(raspbian, 'etc/sudoers.d/010_pi-nopasswd')).decode('ascii')
    if 'pi ALL=(ALL) NOPASSWD: ALL' not in policy:
        raise RuntimeError('Stock pi sudo policy was not found; it will not be expanded')
    lightdm = read_bytes(safe_path(raspbian, 'etc/lightdm/lightdm.conf')).decode('utf-8')
    if not any(line.strip() == 'autologin-user=pi' for line in lightdm.splitlines()):
        raise RuntimeError('Existing desktop autologin is not ready; installer will not change it')
    if os.path.lexists(safe_path(raspbian, 'home/pi/.cache/skydeck-preview')):
        raise RuntimeError('The dedicated preview browser cache already exists; review it first')
    for tree, relative in (('raspbian', 'usr/local/lib/skydeck-preview'),
                           ('recalbox', 'recalbox/share/system/skydeck-preview'),
                           ('recalbox', 'recalbox/share/roms/skydeck-preview')):
        if os.path.lexists(safe_path(roots[tree], relative)):
            raise RuntimeError('Preview-owned directory already exists; review/rollback first: ' + relative)
    for path in ('usr/bin/python2.7', 'usr/bin/chromium-browser', 'lib/systemd/system/ssh.service'):
        if not os.path.isfile(safe_path(raspbian, path)):
            raise RuntimeError('Missing inspected prerequisite: ' + path)
    if os.path.lexists(safe_path(raspbian, 'etc/ssh/sshd_not_to_be_run')):
        raise RuntimeError('SSH is explicitly blocked; installer will not override that')
    if os.readlink(safe_path(raspbian, 'sbin/reboot', final_link=True)) != '/bin/systemctl':
        raise RuntimeError('Raspbian reboot is not the inspected systemd implementation')
    keygen = safe_path(raspbian, 'etc/systemd/system/multi-user.target.wants/regenerate_ssh_host_keys.service', final_link=True)
    key_names = [name for name in os.listdir(safe_path(raspbian, 'etc/ssh'))
                 if name.startswith('ssh_host_') and name.endswith('_key')]
    if not key_names and not (os.path.islink(keygen) and os.readlink(keygen) == '/lib/systemd/system/regenerate_ssh_host_keys.service'):
        raise RuntimeError('No host keys and stock key-generation service is not enabled')
    plan = []
    for source, dest, mode in (
            ('guard.py', 'usr/local/lib/skydeck-preview/guard.py', 0o755),
            ('ssh_warning.py', 'usr/local/lib/skydeck-preview/ssh_warning.py', 0o755),
            ('kiosk.py', 'usr/local/lib/skydeck-preview/kiosk.py', 0o755),
            ('bridge_ready.py', 'usr/local/lib/skydeck-preview/bridge_ready.py', 0o755),
            ('skydeck-preview-guard.service', 'etc/systemd/system/skydeck-preview-guard.service', 0o644)):
        add_file(plan, roots, 'raspbian', dest, read_bytes(os.path.join(payload, source)), mode)
    add_file(plan, roots, 'raspbian', 'home/pi/.config/autostart/skydeck-preview.desktop',
             read_bytes(os.path.join(payload, 'skydeck-preview.desktop')), uid=1000, gid=1000)
    add_link(plan, roots, 'raspbian', 'etc/systemd/system/multi-user.target.wants/skydeck-preview-guard.service',
             '/etc/systemd/system/skydeck-preview-guard.service')
    add_link(plan, roots, 'raspbian', 'etc/systemd/system/multi-user.target.wants/ssh.service',
             '/lib/systemd/system/ssh.service')
    masked = safe_path(raspbian, 'etc/systemd/system/ssh.service', final_link=True)
    if os.path.islink(masked) and os.readlink(masked) == '/dev/null':
        raise RuntimeError('SSH is masked; installer will not unmask it')
    source_cfg = safe_path(roots['recalbox'], USER_CFG)
    if not os.path.exists(source_cfg):
        source_cfg = safe_path(roots['recalbox'], STOCK_CFG)
    original = read_bytes(source_cfg)
    xml = ET.fromstring(original)
    if xml.tag != 'systemList' or any(s.findtext('name') == SYSTEM_NAME for s in xml.findall('system')):
        raise RuntimeError('Existing systems config is invalid or already has this launcher')
    entry = ET.Element('system')
    for tag, value in (('fullname', 'Sky Deck TV'), ('name', SYSTEM_NAME),
                       ('path', '/recalbox/share/roms/skydeck-preview'),
                       ('extension', '.sh .SH'), ('command', '/bin/sh %ROM%'),
                       ('platform', 'ignore'), ('theme', 'skydeck-preview')):
        ET.SubElement(entry, tag).text = value
    closing = original.rfind(b'</systemList>')
    if closing < 0 or original[closing + len(b'</systemList>'):].strip():
        raise RuntimeError('Unexpected systems XML closing structure')
    amended = original[:closing] + ET.tostring(entry, encoding='utf-8') + b'\n' + original[closing:]
    parsed = ET.fromstring(amended)
    if [ET.tostring(s) for s in parsed.findall('system')[:-1]] != [ET.tostring(s) for s in xml.findall('system')]:
        raise RuntimeError('Existing system entries were not preserved')
    add_file(plan, roots, 'recalbox', USER_CFG, amended, allow_existing=True)
    add_file(plan, roots, 'recalbox', 'recalbox/share/system/skydeck-preview/check_no_game.py',
             read_bytes(os.path.join(payload, 'check_no_game.py')), 0o755)
    add_file(plan, roots, 'recalbox', 'recalbox/share/roms/skydeck-preview/Start-SkyDeck.sh',
             read_bytes(os.path.join(payload, 'Start-SkyDeck.sh')), 0o755)
    game = ET.Element('gameList')
    item = ET.SubElement(game, 'game')
    ET.SubElement(item, 'path').text = './Start-SkyDeck.sh'
    ET.SubElement(item, 'name').text = 'Sky Deck TV'
    ET.SubElement(item, 'desc').text = 'Open the temporary TV preview. L+R+Select+Start held three seconds returns to games.'
    add_file(plan, roots, 'recalbox', 'recalbox/share/roms/skydeck-preview/gamelist.xml',
             b'<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(game, encoding='utf-8') + b'\n')
    return plan


def desired(item):
    value = {key: item[key] for key in ('kind', 'mode', 'uid', 'gid')}
    if item['kind'] == 'file':
        value['sha256'] = digest(item['data'])
    else:
        value['target'] = item['target']
    return value


def ensure_parents(roots, item, manifest):
    parts = item['relative'].split('/')[:-1]
    for count in range(1, len(parts) + 1):
        relative = '/'.join(parts[:count])
        path = safe_path(roots[item['tree']], relative)
        if not os.path.isdir(path):
            os.mkdir(path, 0o755)
            manifest['createdDirectories'].append({'tree': item['tree'], 'relative': relative})
            os.chown(path, item['uid'], item['gid'])
            # Recalbox SSH may set umask077, and SGID parents propagate their bit.
            # chmod after chown establishes the intended mode on NEW dirs only.
            os.chmod(path, 0o755)


def restore_entry(roots, change, backup):
    path = safe_path(roots[change['tree']], change['relative'], final_link=True)
    before = change['before']
    if before['kind'] == 'absent':
        if os.path.lexists(path):
            os.unlink(path)
            fsync_dir(os.path.dirname(path))
    elif before['kind'] == 'symlink':
        atomic_link(path, before['target'])
        if hasattr(os, 'lchown'):
            os.lchown(path, before['uid'], before['gid'])
    else:
        data = read_bytes(os.path.join(backup, before['backup']))
        if digest(data) != before['sha256']:
            raise RuntimeError('Backup checksum mismatch; nothing restored for ' + path)
        atomic_file(path, data, before['mode'], before['uid'], before['gid'])
        os.utime(path, (before['atime'], before['mtime']))


def restore_all(roots, manifest, backup):
    errors = []
    for change in reversed(manifest['changes']):
        try:
            restore_entry(roots, change, backup)
        except Exception as error:
            errors.append(change['relative'] + ': ' + str(error))
    for item in reversed(manifest['createdDirectories']):
        path = safe_path(roots[item['tree']], item['relative'])
        if os.path.isdir(path):
            try:
                os.rmdir(path)
            except OSError:
                pass  # Never delete contents that appeared after installation.
    return errors


def apply_plan(roots, plan, backup, fail_after=None):
    if os.path.lexists(backup):
        raise RuntimeError('Backup destination must be new')
    os.makedirs(backup, 0o700)
    os.mkdir(os.path.join(backup, 'originals'), 0o700)
    manifest = {'format': 1, 'status': 'preparing', 'createdAt': datetime.datetime.utcnow().isoformat() + 'Z',
                'raspbianDevice': DEVICE, 'changes': [], 'createdDirectories': [], 'rollbackErrors': []}
    # Back up every original before the first target mutation.
    for index, item in enumerate(plan):
        path = safe_path(roots[item['tree']], item['relative'], final_link=True)
        before = snapshot(path)
        if before['kind'] == 'file':
            before['backup'] = 'originals/%03d' % index
            atomic_file(os.path.join(backup, before['backup']), read_bytes(path))
        manifest['changes'].append({'tree': item['tree'], 'relative': item['relative'],
                                    'before': before, 'after': desired(item)})
    atomic_file(os.path.join(backup, 'rollback_preview.py'), read_bytes(__file__), 0o700)
    helper = os.path.join(PAYLOAD, 'check_no_game.py')
    if not os.path.isfile(helper):
        helper = os.path.join(HERE, 'check_no_game.py')
    atomic_file(os.path.join(backup, 'check_no_game.py'), read_bytes(helper), 0o700)
    command = '#!/bin/sh\nexec /usr/bin/python ' + pipes.quote(os.path.join(backup, 'rollback_preview.py'))
    command += ' --rollback ' + pipes.quote(backup) + ' "$@"\n'
    atomic_file(os.path.join(backup, 'rollback.sh'), command.encode('utf-8'), 0o700)
    manifest['status'] = 'prepared'
    save_manifest(backup, manifest)
    try:
        for index, item in enumerate(plan):
            ensure_parents(roots, item, manifest)
            save_manifest(backup, manifest)
            path = safe_path(roots[item['tree']], item['relative'], final_link=True)
            if not same_state(snapshot(path), manifest['changes'][index]['before']):
                raise RuntimeError('Target changed after preflight: ' + path)
            if item['kind'] == 'file':
                atomic_file(path, item['data'], item['mode'], item['uid'], item['gid'])
            else:
                atomic_link(path, item['target'])
            if not same_state(snapshot(path), desired(item)):
                raise RuntimeError('Installed file verification failed: ' + path)
            if fail_after is not None and index + 1 == fail_after:
                raise RuntimeError('Injected fixture failure')
        manifest['status'] = 'installed'
        save_manifest(backup, manifest)
        return manifest
    except Exception:
        manifest['rollbackErrors'] = restore_all(roots, manifest, backup)
        manifest['status'] = 'rollback-error' if manifest['rollbackErrors'] else 'rolled-back'
        save_manifest(backup, manifest)
        raise


def validate_rollback(roots, manifest, backup):
    if manifest.get('format') != 1 or manifest.get('raspbianDevice') != DEVICE:
        raise RuntimeError('Unrecognized backup manifest')
    for change in manifest['changes']:
        current = snapshot(safe_path(roots[change['tree']], change['relative'], final_link=True))
        if not same_state(current, change['after']) and not same_state(current, change['before']):
            raise RuntimeError('Changed since installation; manual review required: ' + change['relative'])
        before = change['before']
        if before['kind'] == 'file':
            original = safe_path(backup, before['backup'])
            if digest(read_bytes(original)) != before['sha256']:
                raise RuntimeError('Backup checksum mismatch')


def preflight_host(require_stopped=False):
    if os.geteuid() != 0 or read_bytes('/recalbox/recalbox.version').strip() != b'17.12.02':
        raise RuntimeError('Run as root on the inspected Recalbox17.12.02 only')
    if b'root=/dev/mmcblk0p9' not in read_bytes('/proc/cmdline').split():
        raise RuntimeError('Current game root is not the inspected partition9')
    if not os.access('/sys/module/bcm2709/parameters/reboot_part', os.W_OK):
        raise RuntimeError('The inspected one-time boot selector is unavailable')
    mounts = read_bytes('/proc/mounts').decode('ascii')
    if any(line.split()[0] == DEVICE for line in mounts.splitlines()):
        raise RuntimeError('Raspbian root is already mounted; refuse nested/live installation')
    # Load only the local reviewed helper, never execute a game or reboot.
    import imp
    helper_path = os.path.join(PAYLOAD, 'check_no_game.py') if os.path.isdir(PAYLOAD) else os.path.join(HERE, 'check_no_game.py')
    helper = imp.load_source('skydeck_no_game', helper_path)
    if helper.active_games():
        raise RuntimeError('An emulator is still running')
    if require_stopped:
        with open(os.devnull, 'wb') as sink:
            result = subprocess.call(['pidof', 'emulationstation'], stdout=sink)
        if result == 0:
            raise RuntimeError('Stop EmulationStation cleanly before applying or rolling back')


def validate_boot(cmdline, config):
    words = cmdline.decode('ascii').split()
    if 'root=/dev/mmcblk0p7' not in words or any(word.startswith(('init=', 'rdinit=')) for word in words):
        raise RuntimeError('Raspbian boot root/initialization differs; do not boot it automatically')
    for raw in config.decode('ascii').splitlines():
        line = raw.split('#', 1)[0].strip().lower()
        if line.startswith(('program_', 'reboot_part=', 'boot_partition=', 'include ')):
            raise RuntimeError('Boot programming/override/include needs manual review; firmware remains untouched')


@contextlib.contextmanager
def mounted(writable=False, boot=False):
    if boot and writable:
        raise RuntimeError('The boot partition may only be inspected read-only')
    folder = tempfile.mkdtemp(prefix='skydeck-install-', dir='/tmp')
    active = False
    try:
        device = '/dev/mmcblk0p6' if boot else DEVICE
        filesystem = 'vfat' if boot else 'ext4'
        options = 'ro' if boot else ('rw,noatime' if writable else 'ro,noload')
        subprocess.check_call(['mount', '-t', filesystem, '-o', options, device, folder])
        active = True
        yield folder
    finally:
        if active:
            subprocess.check_call(['umount', folder])
        os.rmdir(folder)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true', help='Explicitly install or restore files; never reboot')
    parser.add_argument('--rollback', metavar='BACKUP', help='Preview rollback of a versioned backup; add --apply to restore')
    args = parser.parse_args(argv)
    preflight_host(require_stopped=args.apply)
    if args.rollback:
        backup = os.path.abspath(args.rollback)
        if not backup.startswith(BACKUPS + '/') or os.path.islink(backup):
            raise RuntimeError('Rollback must use a versioned backup under ' + BACKUPS)
        manifest = json.loads(read_bytes(os.path.join(backup, 'manifest.json')).decode('utf-8'))
        with mounted(writable=args.apply) as root:
            roots = {'raspbian': root, 'recalbox': '/'}
            validate_rollback(roots, manifest, backup)
            if args.apply:
                manifest['rollbackErrors'] = restore_all(roots, manifest, backup)
                manifest['status'] = 'rollback-error' if manifest['rollbackErrors'] else 'rolled-back'
                save_manifest(backup, manifest)
                if manifest['rollbackErrors']:
                    raise RuntimeError('Rollback needs review: ' + repr(manifest['rollbackErrors']))
        print(json.dumps({'mode': 'rollback-applied' if args.apply else 'rollback-preview', 'backup': backup,
                          'files': len(manifest['changes']), 'status': manifest['status']}, indent=2))
        return
    with mounted(boot=True) as boot:
        validate_boot(read_bytes(os.path.join(boot, 'cmdline.txt')), read_bytes(os.path.join(boot, 'config.txt')))
    with mounted() as root:
        plan = build_plan({'raspbian': root, 'recalbox': '/'})
        preview = [{'tree': item['tree'], 'relative': item['relative'], 'after': desired(item)} for item in plan]
    if not args.apply:
        print(json.dumps({'mode': 'read-only-preview', 'changes': preview}, indent=2, sort_keys=True))
        return
    safe_path('/', BACKUPS.lstrip('/'))
    backup = os.path.join(BACKUPS, datetime.datetime.utcnow().strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:8])
    with mounted(writable=True) as root:
        roots = {'raspbian': root, 'recalbox': '/'}
        plan = build_plan(roots)
        manifest = apply_plan(roots, plan, backup)
    print(json.dumps({'mode': 'installed-not-started', 'backup': backup, 'status': manifest['status'],
                      'files': len(plan), 'next': 'Review manifest, refresh ES when ready; no reboot was requested.'}, indent=2))


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('STOP: ' + str(error), file=sys.stderr)
        sys.exit(1)
