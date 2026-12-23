"""Launcher-only tests: temporary paths and a capture interpreter, never a server."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import tempfile
import unittest

SOURCE=Path(__file__).resolve().parents[1]/'Start Sky Deck.command'
class LauncherTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.base=Path(self.temp.name);self.app=self.base/'clone'/'skydeck';self.app.mkdir(parents=True)
  self.state=self.base/'private state';self.state.mkdir();self.python=self.base/'python env'/'python';self.python.parent.mkdir();self.capture=self.base/'captured.json'
  self.make_python(self.python);self.prepare_app(self.app)
  self.env=os.environ.copy()
  for key in ['SKY_DECK_STATE_DIR','SKY_DECK_PYTHON','SKY_DECK_PORT','SKY_DECK_STATIC_DIR']:self.env.pop(key,None)
  self.env['SKY_TEST_CAPTURE']=str(self.capture)
 def tearDown(self):self.temp.cleanup()
 def prepare_app(self,app):
  app.mkdir(parents=True,exist_ok=True);shutil.copy2(SOURCE,app/'Start Sky Deck.command');(app/'runtime').mkdir(exist_ok=True);(app/'runtime'/'companion.py').write_text('# must not execute\n')
 def make_python(self,path):
  path.parent.mkdir(parents=True,exist_ok=True);path.write_text('#!/usr/bin/env python3\nimport os,json,sys\nfrom pathlib import Path\nPath(os.environ["SKY_TEST_CAPTURE"]).write_text(json.dumps({"argv":sys.argv[1:],"state":os.environ.get("SKY_DECK_STATE_DIR"),"static":os.environ.get("SKY_DECK_STATIC_DIR"),"port":os.environ.get("SKY_DECK_PORT")}))\n');path.chmod(0o755)
 def config(self,text): (self.app/'.env.local').write_text(text)
 def standard(self):return 'SKY_DECK_STATE_DIR="'+str(self.state)+'"\nSKY_DECK_PYTHON="'+str(self.python)+'"\n'
 def run_launcher(self,app=None):
  return subprocess.run(['/bin/bash',str((app or self.app)/'Start Sky Deck.command')],cwd=self.base,env=self.env,stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=5)
 def test_clone_quoted_paths_and_static_override(self):
  self.config(self.standard()+'SKY_DECK_PORT=8877\n');self.env['SKY_DECK_STATIC_DIR']=str(self.state)
  result=self.run_launcher();self.assertEqual(result.returncode,0,result.stderr);value=json.loads(self.capture.read_text())
  self.assertEqual(value['state'],str(self.state.resolve()));self.assertEqual(value['static'],str(self.app.resolve()));self.assertEqual(value['port'],'8877');self.assertEqual(value['argv'],[str(self.app.resolve()/'runtime'/'companion.py')])
 def test_existing_environment_wins(self):
  other=self.base/'environment state';other.mkdir();self.config(self.standard()+'SKY_DECK_PORT=9000\n')
  self.env.update(SKY_DECK_STATE_DIR=str(other),SKY_DECK_PYTHON=str(self.python),SKY_DECK_PORT='8766');result=self.run_launcher();self.assertEqual(result.returncode,0,result.stderr)
  value=json.loads(self.capture.read_text());self.assertEqual(value['state'],str(other.resolve()));self.assertEqual(value['port'],'8766')
 def test_shell_metacharacters_stay_literal(self):
  state=self.base/'state $(touch INJECTED) `touch BACKTICK` # ;';state.mkdir();python=self.base/'python $(touch PYINJECTED)';self.make_python(python)
  self.config("# harmless comment\nSKY_DECK_STATE_DIR='"+str(state)+"'\nSKY_DECK_PYTHON=\""+str(python)+"\"\n")
  result=self.run_launcher();self.assertEqual(result.returncode,0,result.stderr);self.assertEqual(json.loads(self.capture.read_text())['state'],str(state.resolve()))
  for name in ['INJECTED','BACKTICK','PYINJECTED']:self.assertFalse((self.base/name).exists())
 def test_crlf_and_final_line_without_newline(self):
  self.config((self.standard()+'SKY_DECK_PORT=08765').replace('\n','\r\n'));result=self.run_launcher();self.assertEqual(result.returncode,0,result.stderr);self.assertEqual(json.loads(self.capture.read_text())['port'],'8765')
 def test_reject_unknown_code_duplicate_and_bad_quote(self):
  for extra in ['touch EXECUTED\n','EVIL=$(touch EXECUTED)\n','SKY_DECK_STATIC_DIR=/tmp\n','SKY_DECK_STATE_DIR=/tmp\n','SKY_DECK_PORT="8765\n']:
   with self.subTest(extra=extra):
    self.config(self.standard()+extra);result=self.run_launcher();self.assertNotEqual(result.returncode,0);self.assertFalse(self.capture.exists());self.assertFalse((self.base/'EXECUTED').exists())
 def test_port_validation_never_executes(self):
  for value in ['0','65536','12345678901234567890','8765; touch EXECUTED','$(touch EXECUTED)','']:
   with self.subTest(value=value):
    self.config(self.standard()+'SKY_DECK_PORT='+value+'\n');result=self.run_launcher();self.assertNotEqual(result.returncode,0);self.assertFalse(self.capture.exists());self.assertFalse((self.base/'EXECUTED').exists())
 def test_state_in_repo_and_symlink_back_into_repo_rejected(self):
  internal=self.app/'private';internal.mkdir();alias=self.base/'state alias';alias.symlink_to(internal,target_is_directory=True)
  for state in [internal,alias,self.app]:
   with self.subTest(state=state):
    self.config('SKY_DECK_STATE_DIR="'+str(state)+'"\nSKY_DECK_PYTHON="'+str(self.python)+'"\n');result=self.run_launcher();self.assertNotEqual(result.returncode,0);self.assertFalse(self.capture.exists())
 def test_missing_clone_config_does_not_guess_old_codex_path(self):
  result=self.run_launcher();self.assertNotEqual(result.returncode,0);self.assertFalse(self.capture.exists())
 def test_legacy_layout_falls_back_only_when_present(self):
  app=self.base/'legacy-project'/'outputs'/'living-room-lab';self.prepare_app(app);state=self.base/'legacy-project'/'work'/'living-room-lab';state.mkdir(parents=True);self.make_python(state/'.venv'/'bin'/'python')
  result=self.run_launcher(app);self.assertEqual(result.returncode,0,result.stderr);self.assertEqual(json.loads(self.capture.read_text())['state'],str(state.resolve()))
 def test_empty_existing_value_is_not_replaced(self):
  self.config(self.standard());self.env['SKY_DECK_STATE_DIR']='';result=self.run_launcher();self.assertNotEqual(result.returncode,0);self.assertFalse(self.capture.exists())
 def test_config_symlink_rejected(self):
  target=self.base/'external.env';target.write_text(self.standard());(self.app/'.env.local').symlink_to(target);result=self.run_launcher();self.assertNotEqual(result.returncode,0);self.assertFalse(self.capture.exists())
if __name__=='__main__':unittest.main()
