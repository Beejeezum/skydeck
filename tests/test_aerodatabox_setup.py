"""Offline credential setup tests. Temporary state only; never a server/provider."""

from contextlib import redirect_stderr, redirect_stdout
import importlib.util
import io
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

APP = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("configure_aerodatabox_setup", APP / "runtime" / "configure_aerodatabox.py")
setup = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(setup)
TOKEN = "example-direct-token-for-offline-tests"
OLD_TOKEN = "previous-example-token-for-offline-tests"


class AeroDataBoxSetupTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        # macOS /var and /tmp are symlinks; tests intentionally supply canonical paths.
        self.base = Path(self.temporary.name).resolve()
        self.app = self.base / "clone" / "skydeck"
        (self.app / "runtime").mkdir(parents=True)
        self.state = self.base / "private state"
        self.state.mkdir(mode=0o700)
        self.key = self.state / setup.KEY_NAME
        self.config = self.app / ".env.local"
        self.env = {key: value for key, value in os.environ.items() if not key.startswith("SKY_DECK_")}
        self.env["PYTHONDONTWRITEBYTECODE"] = "1"
        shutil.copy2(APP / "Configure AeroDataBox.command", self.app)
        shutil.copy2(APP / "runtime" / "configure_aerodatabox.py", self.app / "runtime")

    def tearDown(self):
        self.temporary.cleanup()

    def settings(self, state=None, extra=""):
        self.config.write_text('SKY_DECK_STATE_DIR="%s"\nSKY_DECK_PYTHON="%s"\n%s' % (state or self.state, sys.executable, extra))
        self.config.chmod(0o600)

    def previous_key(self):
        self.key.write_text(OLD_TOKEN + "\n")
        self.key.chmod(0o600)

    def wrapper(self, *arguments):
        return subprocess.run(["/bin/bash", str(self.app / "Configure AeroDataBox.command"), *arguments], env=self.env, cwd=self.base, stdin=subprocess.DEVNULL, text=True, capture_output=True, timeout=5)

    def test_atomic_private_save_and_replace(self):
        self.assertTrue(setup.save_key(self.state, " \t" + TOKEN + "\n"))
        self.assertEqual(self.key.read_text(), TOKEN + "\n")
        self.assertEqual(stat.S_IMODE(self.key.stat().st_mode), 0o600)
        before = self.key.stat().st_ino
        self.assertTrue(setup.save_key(self.state, OLD_TOKEN))
        self.assertNotEqual(before, self.key.stat().st_ino)
        self.assertTrue(setup.key_status(self.state))
        self.assertEqual(list(self.state.iterdir()), [self.key])

    def test_umask_cannot_make_key_unreadable_or_public(self):
        previous = os.umask(0o777)
        try:
            setup.save_key(self.state, TOKEN)
        finally:
            os.umask(previous)
        self.assertEqual(stat.S_IMODE(self.key.stat().st_mode), 0o600)

    def test_invalid_values_preserve_existing_key(self):
        self.previous_key()
        invalid = ["", " " * 30, "x" * 15, "x" * 513, " " * 1025 + TOKEN, TOKEN + "\ninside", TOKEN + "\x00", TOKEN + "é", TOKEN + "\x7f", None]
        for token in invalid:
            with self.subTest(kind=type(token).__name__, length=len(token) if isinstance(token, str) else None):
                with self.assertRaises(setup.SetupError) as error:
                    setup.save_key(self.state, token)
                self.assertNotIn(OLD_TOKEN, str(error.exception))
                self.assertNotIn(TOKEN, str(error.exception))
                self.assertEqual(self.key.read_text(), OLD_TOKEN + "\n")
        self.assertEqual(list(self.state.iterdir()), [self.key])

    def test_key_mode_symlink_hardlink_and_oversize_rejected(self):
        self.previous_key()
        self.key.chmod(0o644)
        with self.assertRaises(setup.SetupError):
            setup.save_key(self.state, TOKEN)
        self.assertEqual(self.key.read_text(), OLD_TOKEN + "\n")
        self.key.chmod(0o600)
        original = self.base / "original-secret"
        self.key.rename(original)
        self.key.symlink_to(original)
        with self.assertRaises(setup.SetupError):
            setup.save_key(self.state, TOKEN)
        self.assertEqual(original.read_text(), OLD_TOKEN + "\n")
        self.key.unlink()
        os.link(original, self.key)
        with self.assertRaises(setup.SetupError):
            setup.save_key(self.state, TOKEN)
        self.key.unlink()
        self.key.write_text("x" * 1025)
        self.key.chmod(0o600)
        with self.assertRaises(setup.SetupError):
            setup.save_key(self.state, TOKEN)
        self.assertEqual(self.key.stat().st_size, 1025)

    def test_fifo_is_rejected_without_blocking(self):
        os.mkfifo(self.key, 0o600)
        with self.assertRaises(setup.SetupError):
            setup.key_status(self.state)

    def test_group_writable_state_rejected(self):
        self.state.chmod(0o770)
        with self.assertRaises(setup.SetupError):
            setup.save_key(self.state, TOKEN)
        self.assertFalse(self.key.exists())

    def test_other_owner_rejected(self):
        self.previous_key()
        with mock.patch.object(setup.os, "getuid", return_value=os.getuid() + 1):
            with self.assertRaises(setup.SetupError):
                setup.save_key(self.state, TOKEN)
        self.assertEqual(self.key.read_text(), OLD_TOKEN + "\n")

    def test_symlink_state_and_ancestor_rejected(self):
        alias = self.base / "alias"
        alias.symlink_to(self.state, target_is_directory=True)
        for path in [alias, alias / "nested"]:
            if path.name == "nested":
                (self.state / "nested").mkdir()
            with self.subTest(path=path), self.assertRaises(OSError):
                setup.save_key(path, TOKEN)
        self.assertFalse(self.key.exists())

    def test_atomic_replace_failure_preserves_existing_and_cleans_temp(self):
        self.previous_key()
        with mock.patch.object(setup.os, "replace", side_effect=OSError("sensitive diagnostics must not escape")):
            with self.assertRaises(OSError):
                setup.save_key(self.state, TOKEN)
        self.assertEqual(self.key.read_text(), OLD_TOKEN + "\n")
        self.assertEqual(list(self.state.iterdir()), [self.key])

    def test_file_sync_failure_preserves_existing_and_cleans_temp(self):
        self.previous_key()
        with mock.patch.object(setup.os, "fsync", side_effect=OSError("example I/O failure")):
            with self.assertRaises(OSError):
                setup.save_key(self.state, TOKEN)
        self.assertEqual(self.key.read_text(), OLD_TOKEN + "\n")
        self.assertEqual(list(self.state.iterdir()), [self.key])

    def test_concurrent_key_change_aborts_without_overwriting_it(self):
        self.previous_key()
        original_check = setup._existing_key
        checks = 0
        def another_writer(directory):
            nonlocal checks
            checks += 1
            if checks == 2:
                self.key.write_text("another-valid-example-direct-token\n")
            return original_check(directory)
        with mock.patch.object(setup, "_existing_key", side_effect=another_writer):
            with self.assertRaises(setup.SetupError):
                setup.save_key(self.state, TOKEN)
        self.assertEqual(self.key.read_text(), "another-valid-example-direct-token\n")
        self.assertEqual(list(self.state.iterdir()), [self.key])

    def test_key_length_boundaries_and_raw_size_limit(self):
        self.assertEqual(setup.validate_key("x" * 16), "x" * 16)
        self.assertEqual(setup.validate_key("x" * 512), "x" * 512)
        self.assertEqual(setup.validate_key(" " * 512 + "x" * 512), "x" * 512)
        with self.assertRaises(setup.SetupError):
            setup.validate_key(" " * 513 + "x" * 512)

    def test_post_commit_directory_sync_reports_saved_status(self):
        self.previous_key()
        real_sync = os.fsync
        def fail_directory_sync(fd):
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                raise OSError("directory sync unavailable")
            return real_sync(fd)
        with mock.patch.object(setup.os, "fsync", side_effect=fail_directory_sync):
            self.assertFalse(setup.save_key(self.state, TOKEN))
        self.assertEqual(self.key.read_text(), TOKEN + "\n")
        self.assertEqual(stat.S_IMODE(self.key.stat().st_mode), 0o600)

    def test_literal_env_and_existing_env_precedence(self):
        literal = self.base / 'state $(touch INJECTED) `touch BACKTICK` # ;'
        literal.mkdir()
        self.settings(literal, 'SKY_DECK_PORT=08765\n')
        self.assertEqual(setup.resolve_state(self.app, {}), literal)
        self.assertEqual(setup.resolve_state(self.app, {"SKY_DECK_STATE_DIR": str(self.state)}), self.state)
        for name in ["INJECTED", "BACKTICK"]:
            self.assertFalse((self.base / name).exists())

    def test_bad_env_settings_do_not_echo_values(self):
        for content in ['TOKEN=' + TOKEN, 'SKY_DECK_PORT="8765', 'touch ' + TOKEN, 'SKY_DECK_PORT=8765\nSKY_DECK_PORT=8766']:
            self.config.write_text(content)
            with self.subTest(content=content), self.assertRaises(setup.SetupError) as error:
                setup.read_env_local(self.app)
            self.assertNotIn(TOKEN, str(error.exception))

    def test_config_symlink_and_unsafe_permissions_rejected(self):
        self.settings()
        self.config.chmod(0o666)
        with self.assertRaises(setup.SetupError):
            setup.resolve_state(self.app, {})
        self.config.chmod(0o600)
        target = self.base / "external.env"
        self.config.rename(target)
        self.config.symlink_to(target)
        with self.assertRaises(OSError):
            setup.resolve_state(self.app, {})

    def test_internal_missing_relative_empty_state_and_invalid_port_rejected(self):
        inside = self.app / "private"
        inside.mkdir()
        for value in [str(inside), str(self.app), "relative", "", str(self.base / "missing")]:
            self.settings()
            with self.subTest(state=value), self.assertRaises((setup.SetupError, OSError)):
                setup.resolve_state(self.app, {"SKY_DECK_STATE_DIR": value})
        self.settings(extra="SKY_DECK_PORT=8765; touch INJECTED\n")
        with self.assertRaises(setup.SetupError):
            setup.resolve_state(self.app, {})

    def test_legacy_fallback_only_when_present(self):
        legacy = self.app.parent.parent / "work" / "living-room-lab"
        with self.assertRaises(OSError):
            setup.resolve_state(self.app, {})
        legacy.mkdir(parents=True)
        self.assertEqual(setup.resolve_state(self.app, {}), legacy)

    def test_wrapper_status_paths_crlf_and_environment_precedence(self):
        self.settings(extra="SKY_DECK_PORT=08765")
        self.config.write_bytes(self.config.read_bytes().replace(b"\n", b"\r\n"))
        self.previous_key()
        result = self.wrapper("--status")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("key configured", result.stdout)
        alternate = self.base / "other state"
        alternate.mkdir()
        self.env["SKY_DECK_STATE_DIR"] = str(alternate)
        result = self.wrapper("--status")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("not configured", result.stdout)
        self.assertNotIn(TOKEN, result.stdout + result.stderr)
        self.assertNotIn(OLD_TOKEN, result.stdout + result.stderr)

    def test_wrapper_literal_malicious_setting_is_never_executed(self):
        literal = self.base / 'state $(touch INJECTED) `touch BACKTICK` # ;'
        literal.mkdir()
        self.settings(literal)
        result = self.wrapper("--status")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.config.write_text(self.config.read_text() + "EVIL=$(touch INJECTED)\n")
        result = self.wrapper("--status")
        self.assertNotEqual(result.returncode, 0)
        for name in ["INJECTED", "BACKTICK"]:
            self.assertFalse((self.base / name).exists())

    def test_wrapper_refuses_noninteractive_paste_and_secret_arguments(self):
        self.settings()
        result = self.wrapper()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.key.exists())
        result = self.wrapper(TOKEN)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn(TOKEN, result.stdout + result.stderr)

    def test_interactive_main_hides_key_and_sanitizes_io_errors(self):
        self.settings()
        for failure in [None, OSError(TOKEN)]:
            output = io.StringIO()
            error = io.StringIO()
            with mock.patch.object(setup, "__file__", str(self.app / "runtime" / "configure_aerodatabox.py")), mock.patch.dict(os.environ, self.env, clear=True), mock.patch.object(sys.stdin, "isatty", return_value=True), mock.patch.object(setup.getpass, "getpass", return_value=TOKEN), redirect_stdout(output), redirect_stderr(error):
                if failure:
                    with mock.patch.object(setup, "save_key", side_effect=failure):
                        result = setup.main([])
                else:
                    result = setup.main([])
            self.assertEqual(result, 1 if failure else 0)
            self.assertNotIn(TOKEN, output.getvalue() + error.getvalue())
        self.assertEqual(self.key.read_text(), TOKEN + "\n")

    def test_getpass_fallback_never_echoes(self):
        self.settings()
        with mock.patch.object(setup, "__file__", str(self.app / "runtime" / "configure_aerodatabox.py")), mock.patch.dict(os.environ, self.env, clear=True), mock.patch.object(sys.stdin, "isatty", return_value=True), mock.patch.object(setup.getpass, "getpass", side_effect=setup.getpass.GetPassWarning("hidden input unavailable")), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(setup.main([]), 1)
        self.assertFalse(self.key.exists())


if __name__ == "__main__":
    unittest.main()
