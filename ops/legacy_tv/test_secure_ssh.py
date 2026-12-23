"""Offline CLI safeguards; no real SSH configuration or process changes."""
import contextlib
import importlib.util
import io
from pathlib import Path
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('legacy_secure_ssh',Path(__file__).with_name('secure_ssh.py'))
secure=importlib.util.module_from_spec(spec);spec.loader.exec_module(secure)

class ExplicitPolicyTests(unittest.TestCase):
    def test_default_preview_does_not_read_files_or_run_commands(self):
        with patch('builtins.open',side_effect=AssertionError('No file access')), patch.object(secure.os,'geteuid',side_effect=AssertionError('No root needed for preview')), patch.object(secure.subprocess,'check_call',side_effect=AssertionError('No commands')), contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(secure.main([]),0)
        self.assertIn('No files changed',output.getvalue())
    def test_apply_requires_explicit_independent_key_verification(self):
        with patch('builtins.open',side_effect=AssertionError('No file access before acknowledgement')):
            with self.assertRaisesRegex(RuntimeError,'separate dedicated-key login'):
                secure.main(['--apply'])
    def test_acknowledgement_still_requires_root_before_file_access(self):
        with patch.object(secure.os,'geteuid',return_value=1000), patch('builtins.open',side_effect=AssertionError('No file access')):
            with self.assertRaisesRegex(RuntimeError,'administrator connection'):
                secure.main(['--apply','--key-verified'])

if __name__=='__main__':unittest.main()
