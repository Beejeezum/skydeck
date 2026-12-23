"""One-shot demo selection fixtures; never launches a browser or reads real flags."""
import importlib.util
import os
from pathlib import Path
import tempfile
import types
import unittest
import warnings
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module
kiosk=load('one_shot_kiosk',HERE/'payload/kiosk.py')
ready=load('one_shot_ready',HERE/'payload/bridge_ready.py')

class OneShotDemoTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.parent=Path(self.tmp.name)/'private';self.parent.mkdir(mode=0o700)
        self.flag=self.parent/'demo-flights-once';self.uid=os.getuid()
    def arm(self,content=b'demo-flights\n'):
        self.flag.write_bytes(content);self.flag.chmod(0o600)
    def consume(self,path=None):return kiosk.consume_demo_once(self.uid,str(path or self.flag))
    def test_private_owned_flag_is_consumed_once_then_next_launch_is_live(self):
        self.arm();self.assertEqual(kiosk.select_url(self.uid,str(self.flag)),kiosk.DEMO_URL)
        self.assertFalse(self.flag.exists());self.assertEqual(kiosk.select_url(self.uid,str(self.flag)),kiosk.LIVE_URL)
        self.assertEqual(kiosk.chromium_command(kiosk.DEMO_URL,'/synthetic/cache')[-1],ready.DEMO_URL)
        self.assertEqual(kiosk.chromium_command(kiosk.LIVE_URL,'/synthetic/cache')[-1],ready.LIVE_URL)
    def test_missing_and_invalid_contents_default_live_without_consumption(self):
        self.assertFalse(self.consume())
        for content in (b'',b'demo=flights\n',b'http://example.com',b'demo-flights\x00\n',b'x'*33):
            self.arm(content);self.assertFalse(self.consume());self.assertTrue(self.flag.exists())
    def test_unsafe_file_or_parent_permissions_default_live(self):
        self.arm();self.flag.chmod(0o644);self.assertFalse(self.consume())
        self.flag.chmod(0o600);self.parent.chmod(0o755);self.assertFalse(self.consume())
        self.assertTrue(self.flag.exists())
    def test_foreign_owner_symlinks_and_hardlinks_are_refused(self):
        self.arm();original=os.lstat
        def foreign(path):
            value=original(path)
            if str(path)==str(self.flag):
                return types.SimpleNamespace(st_mode=value.st_mode,st_uid=self.uid+1,st_nlink=1,st_size=value.st_size)
            return value
        with patch.object(kiosk.os,'lstat',side_effect=foreign):self.assertFalse(self.consume())
        other=self.parent/'other';self.flag.rename(other);self.flag.symlink_to(other)
        self.assertFalse(self.consume());self.flag.unlink();os.link(other,self.flag)
        self.assertFalse(self.consume());self.flag.unlink();os.link(other,self.flag);self.flag.unlink()
        alias=Path(self.tmp.name)/'alias';alias.symlink_to(self.parent);self.assertFalse(self.consume(alias/'other'))
    def test_replaced_flag_is_never_consumed(self):
        self.arm();original=os.lstat;reads=[0]
        def replaced(path):
            if str(path)==str(self.flag):
                reads[0]+=1
                if reads[0]==2:
                    self.flag.rename(self.parent/'original');self.arm()
            return original(path)
        with patch.object(kiosk.os,'lstat',side_effect=replaced):self.assertFalse(self.consume())
        self.assertTrue(self.flag.exists())
    def test_cannot_select_demo_when_consumption_fails(self):
        self.arm()
        with patch.object(kiosk.os,'unlink',side_effect=OSError('fixture refusal')):self.assertFalse(self.consume())
        self.assertTrue(self.flag.exists())
    def test_arbitrary_urls_cannot_be_passed_to_chromium(self):
        for url in ('https://example.com/',kiosk.DEMO_URL+'&extra=1',kiosk.LIVE_URL+'&demo=other'):
            with self.assertRaises(ValueError):kiosk.chromium_command(url,'/synthetic/cache')
    def test_kiosk_remains_python2_grammar_compatible(self):
        with warnings.catch_warnings():
            warnings.simplefilter('ignore',PendingDeprecationWarning)
            from lib2to3.refactor import RefactoringTool
            RefactoringTool([]).refactor_string((HERE/'payload/kiosk.py').read_text(),'kiosk.py')

if __name__=='__main__':unittest.main()
