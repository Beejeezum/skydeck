#!/usr/bin/env python3
"""Save a direct AeroDataBox key privately. No network or secret CLI arguments."""

import getpass
import os
from pathlib import Path
import re
import stat
import sys
import uuid
import warnings

KEY_NAME = "aerodatabox-key.txt"
MAX_KEY_FILE_BYTES = 1024
ALLOWED_SETTINGS = {"SKY_DECK_STATE_DIR", "SKY_DECK_PYTHON", "SKY_DECK_PORT"}
ASCII_WHITESPACE = " \t\r\n\v\f"


class SetupError(Exception):
    """Messages are fixed descriptions, never user-supplied values or secrets."""


def _owned_safe(info, *, exact_mode=None):
    if info.st_uid != os.getuid():
        raise SetupError("Private setup files and state must belong to the current user.")
    mode = stat.S_IMODE(info.st_mode)
    if (exact_mode is not None and mode != exact_mode) or mode & 0o022:
        raise SetupError("Unsafe permissions: state/config must not be group/world writable; the key must be 0600.")


def _directory_fd(path):
    """Walk an absolute directory path without following any symlink component."""
    path = Path(path)
    if not path.is_absolute() or ".." in path.parts:
        raise SetupError("Use an existing absolute state directory without symlinks or '..'.")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    current = os.open(path.anchor, flags)
    try:
        for component in path.parts[1:]:
            next_fd = os.open(component, flags, dir_fd=current)
            os.close(current)
            current = next_fd
        return current
    except BaseException:
        os.close(current)
        raise


def read_env_local(app_dir):
    """Read the launcher's three literal settings; this is deliberately not a shell."""
    app_dir = Path(app_dir).resolve()
    config = app_dir / ".env.local"
    if not os.path.lexists(config):
        return {}
    fd = os.open(config, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise SetupError(".env.local must be a regular local file with no symlink or hard links.")
        _owned_safe(info)
        if info.st_size > 65536:
            raise SetupError(".env.local is too large.")
        with os.fdopen(fd, "rb") as stream:
            fd = None
            raw = stream.read(65537)
        if len(raw) > 65536 or b"\x00" in raw:
            raise SetupError("Invalid .env.local contents.")
        try:
            content = raw.decode("utf-8")
        except UnicodeError:
            raise SetupError(".env.local must contain UTF-8 text.") from None
        result = {}
        for number, line in enumerate(content.split("\n"), 1):
            if line.endswith("\r"):
                line = line[:-1]
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            if "=" not in line:
                raise SetupError("Invalid .env.local assignment at line %d." % number)
            key, value = line.split("=", 1)
            if key not in ALLOWED_SETTINGS or key in result:
                raise SetupError("Unsupported or duplicate .env.local setting at line %d." % number)
            if value.startswith(('"', "'")):
                if len(value) < 2 or value[-1] != value[0]:
                    raise SetupError("Unmatched .env.local quote at line %d." % number)
                value = value[1:-1]
            result[key] = value
        return result
    finally:
        if fd is not None:
            os.close(fd)


def resolve_state(app_dir, environ=None):
    app_dir = Path(app_dir).resolve()
    environ = os.environ if environ is None else environ
    settings = read_env_local(app_dir)
    settings.update({key: environ[key] for key in ALLOWED_SETTINGS if key in environ})
    if "SKY_DECK_STATE_DIR" in settings:
        state = Path(settings["SKY_DECK_STATE_DIR"])
    else:
        state = app_dir.parent.parent / "work" / "living-room-lab"
    if not state.is_absolute() or str(state) in ("", "."):
        raise SetupError("Set SKY_DECK_STATE_DIR to the existing external absolute state directory.")
    # Resolve only for the containment check; opening below independently rejects links.
    canonical = state.resolve()
    if canonical == app_dir or app_dir in canonical.parents:
        raise SetupError("Keep private state outside the application/repository directory.")
    if "SKY_DECK_PORT" in settings:
        port = settings["SKY_DECK_PORT"]
        if not re.fullmatch(r"[0-9]{1,5}", port) or not 1 <= int(port) <= 65535:
            raise SetupError("SKY_DECK_PORT must be a decimal port from 1 to 65535.")
    fd = _directory_fd(state)
    try:
        _owned_safe(os.fstat(fd))
    finally:
        os.close(fd)
    return state


def validate_key(value):
    """Contract shared with the backend: <=1024 raw bytes, 16..512 token chars."""
    if not isinstance(value, str):
        raise SetupError("Invalid key: paste the direct API token as text.")
    try:
        raw = value.encode("ascii")
    except UnicodeError:
        raise SetupError("Invalid key: use 16 to 512 printable ASCII characters without internal whitespace.") from None
    token = value.strip(ASCII_WHITESPACE)
    if len(raw) > MAX_KEY_FILE_BYTES or not 16 <= len(token) <= 512 or any(not 33 <= ord(c) <= 126 for c in token):
        raise SetupError("Invalid key: use 16 to 512 printable ASCII characters without internal whitespace.")
    return token


def _existing_key(directory):
    try:
        before = os.stat(KEY_NAME, dir_fd=directory, follow_symlinks=False)
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
        raise SetupError("The key must be a regular file with no symlink or hard links.")
    _owned_safe(before, exact_mode=0o600)
    if before.st_size > MAX_KEY_FILE_BYTES:
        raise SetupError("The existing key file is invalid; it was left unchanged.")
    fd = os.open(KEY_NAME, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise SetupError("The key must be a regular file with no symlink or hard links.")
        _owned_safe(info, exact_mode=0o600)
        if (before.st_dev, before.st_ino) != (info.st_dev, info.st_ino):
            raise SetupError("The key file changed during setup; nothing was saved.")
        raw = os.read(fd, MAX_KEY_FILE_BYTES + 1)
        try:
            validate_key(raw.decode("ascii"))
        except UnicodeError:
            raise SetupError("The existing key file is invalid; it was left unchanged.") from None
        return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
    finally:
        os.close(fd)


def key_status(state):
    directory = _directory_fd(state)
    try:
        _owned_safe(os.fstat(directory))
        return _existing_key(directory) is not None
    finally:
        os.close(directory)


def save_key(state, value):
    """Validate before changing anything, then atomically replace with a 0600 file.

    Return False only if the committed file's directory sync is unsupported/failed.
    A failure before the atomic commit leaves the existing key unchanged.
    """
    payload = (validate_key(value) + "\n").encode("ascii")
    directory = _directory_fd(state)
    temporary = ".aerodatabox-key-%s.tmp" % uuid.uuid4().hex
    created = False
    committed = False
    try:
        _owned_safe(os.fstat(directory))
        previous = _existing_key(directory)
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory)
        created = True
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        if _existing_key(directory) != previous:
            raise SetupError("The key file changed during setup; nothing was saved.")
        os.replace(temporary, KEY_NAME, src_dir_fd=directory, dst_dir_fd=directory)
        committed = True
        try:
            os.fsync(directory)
        except OSError:
            # The rename already committed a complete, valid file. Do not misreport it
            # as an unsuccessful save or risk an unsafe in-place rollback.
            return False
        return True
    finally:
        if created and not committed:
            try:
                os.unlink(temporary, dir_fd=directory)
            except FileNotFoundError:
                pass
        os.close(directory)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv not in ([], ["--status"]):
        print("Use Configure AeroDataBox.command, or run this helper with --status. Never pass a key as an argument.", file=sys.stderr)
        return 2
    try:
        state = resolve_state(Path(__file__).resolve().parents[1])
        configured = key_status(state)
        if argv == ["--status"]:
            print("AeroDataBox key configured." if configured else "AeroDataBox key not configured.")
            return 0
        if not sys.stdin.isatty():
            raise SetupError("Open Configure AeroDataBox.command in Terminal to paste the key privately.")
        print("Use the direct AeroDataBox API key. Input is hidden; no network request will be made.")
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            value = getpass.getpass("Paste direct AeroDataBox API key (hidden): ")
        durable = save_key(state, value)
        del value
        print("AeroDataBox key saved privately. Restart Sky Deck to use it.")
        if not durable:
            print("The complete key was saved; filesystem durability confirmation was unavailable.")
        return 0
    except SetupError as error:
        print(str(error), file=sys.stderr)
        return 1
    except (OSError, ValueError, UnicodeError, EOFError, RuntimeError, getpass.GetPassWarning):
        print("Setup could not complete safely. Check the external state path and its permissions; no key details were printed.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Setup cancelled.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
