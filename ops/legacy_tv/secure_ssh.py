from __future__ import print_function
import argparse
import os
import shutil
import stat
import subprocess
import tempfile

CONFIG = '/etc/ssh/sshd_config'
BACKUP = CONFIG + '.skydeck-before'
HEADER = '# Sky Deck: dedicated key access; factory password is not accepted over SSH.\n'
POLICY = 'PubkeyAuthentication yes\nPasswordAuthentication no\nChallengeResponseAuthentication no\n'

def replace(data, mode):
    fd, temporary = tempfile.mkstemp(prefix='.skydeck-sshd-', dir='/etc/ssh')
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            os.fchmod(stream.fileno(), mode)
            stream.flush()
            os.fsync(stream.fileno())
        subprocess.check_call(['/usr/sbin/sshd', '-t', '-f', temporary])
        os.rename(temporary, CONFIG)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)

def main(argv=None):
    parser = argparse.ArgumentParser(description='Explicit key-only SSH policy for the inspected legacy Pi.')
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--key-verified', action='store_true',
                        help='A separate pinned-host, dedicated-key login has already succeeded.')
    args = parser.parse_args(argv)
    if not args.apply:
        print('Preview only: enable public-key SSH and disable password/challenge authentication. No files changed.')
        return 0
    if not args.key_verified:
        raise RuntimeError('Verify a separate dedicated-key login before --apply --key-verified.')
    if os.geteuid() != 0:
        raise RuntimeError('Run through the already verified administrator connection.')
    if os.path.islink(CONFIG) or not stat.S_ISREG(os.stat(CONFIG).st_mode):
        raise RuntimeError('Unexpected SSH configuration file.')
    original = open(CONFIG, 'rb').read()
    if original.startswith(HEADER.encode('ascii')):
        print('Dedicated-key SSH policy is already installed.')
        return
    if any(line.strip().lower().startswith(b'match ') for line in original.splitlines()):
        raise RuntimeError('Conditional SSH configuration requires manual review.')
    if os.path.lexists(BACKUP):
        raise RuntimeError('Existing backup requires review; no configuration changed.')
    mode = stat.S_IMODE(os.stat(CONFIG).st_mode)
    shutil.copy2(CONFIG, BACKUP)
    os.chmod(BACKUP, 0o600)
    try:
        replace((HEADER + POLICY).encode('ascii') + original, mode)
        subprocess.check_call(['/bin/systemctl', 'reload', 'ssh'])
        effective = subprocess.check_output(['/usr/sbin/sshd', '-T']).decode('ascii').splitlines()
        if not all(setting in effective for setting in ('pubkeyauthentication yes', 'passwordauthentication no', 'challengeresponseauthentication no')):
            raise RuntimeError('Effective SSH policy did not match the requested settings.')
    except Exception:
        replace(original, mode)
        subprocess.call(['/bin/systemctl', 'reload', 'ssh'])
        raise
    print('Verified effective key-only SSH policy; independent key login verification was a required prerequisite.')

if __name__ == '__main__':
    main()
