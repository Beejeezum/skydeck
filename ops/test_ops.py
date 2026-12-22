"""Offline release/rollback tests. No systemd, browser, provider or Pi calls."""
from pathlib import Path
import importlib.util
import io
import json
import os
import re
import sys
import tarfile
import tempfile
import unittest
from unittest import mock
sys.path.insert(0,str(Path(__file__).resolve().parent))
import skydeck_ops as ops
import run_companion

class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.base=Path(self.temp.name);self.root=self.base/'device';self.source=self.base/'source';self.source.mkdir();self.actions=[]
        for name,body in {'sky-deck-demo.html':b'<html>fixture</html>','runtime/companion.py':b'# offline fixture','runtime/requirements.txt':b'# fixture dependencies\n','ops/run_companion.py':b'# fixture launcher','ops/skydeck_ops.py':b'# fixture ops','assets/ambient.js':b'fixture','assets/goes19-southeast-geocolor-snapshot.jpg':b'public-image','tests/test_public.py':b'# public portable test'}.items():self.write(name,body)
    def tearDown(self): self.temp.cleanup()
    def write(self,name,body):
        path=self.source/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(body)
    def stage(self,version):
        self.write('runtime/companion.py',('# release '+version).encode());archive,manifest=ops.build_release(self.source,self.base/'build',version)
        target,verified=ops.stage_release(archive,self.root)
        python=self.root/'envs'/manifest['requirementsSha256']/'bin'/'python';python.parent.mkdir(parents=True,exist_ok=True)
        if not python.exists():python.symlink_to(sys.executable)
        return archive,target,manifest
    def service(self,unit,action): self.actions.append((unit,action))
    def ready(self,url,manifest):
        self.assertEqual(ops.pointer_version(self.root,'current'),manifest['version'])
        identity=json.loads((self.root/'current'/'app'/'release.json').read_text())
        self.assertEqual(identity['buildId'],manifest['buildId'])
    def activate(self,version,**kwargs):return ops.activate_release(self.root,version,service_fn=self.service,ready_fn=self.ready,**kwargs)
    def mutate_archive(self,archive,name,mutation):
        result=self.base/name
        with tarfile.open(archive,'r:gz') as old,tarfile.open(result,'w:gz') as new:
            members=[(m,old.extractfile(m).read()) for m in old]
            for member,body in mutation(members):new.addfile(member,io.BytesIO(body) if member.isreg() else None)
        return result
    def test_build_excludes_private_state_and_keeps_public_media(self):
        for name in ['work/home-location.json','assets/private/secret.json','runtime/cache/data.json','.venv/secret.txt','.git/config','assets/home-location.json','runtime/.env','config/runtime.env']:
            self.write(name,b'SECRET-FIXTURE')
        for suffix in ['webm','ogv','ogg']:self.write('assets/weather.'+suffix,b'public-media')
        archive,manifest=ops.build_release(self.source,self.base/'out','1.0')
        verified=ops.inspect_archive(archive,expected_sha256=ops.sha(archive.read_bytes()))
        names={r['path'] for r in verified['files']}
        self.assertIn('app/assets/goes19-southeast-geocolor-snapshot.jpg',names)
        self.assertIn('app/tests/test_public.py',names)
        for suffix in ['webm','ogv','ogg']:self.assertIn('app/assets/weather.'+suffix,names)
        self.assertFalse(any('SECRET-FIXTURE' in str(v) for v in ops.source_snapshot(self.source).values()))
        self.assertEqual(manifest['buildId'],verified['buildId'])
    def test_source_symlink_and_in_tree_artifacts_refused(self):
        (self.source/'assets'/'linked.png').symlink_to(self.source/'runtime'/'requirements.txt')
        with self.assertRaises(ops.OpsError):ops.build_release(self.source,self.base/'out','1')
        (self.source/'assets'/'linked.png').unlink()
        with self.assertRaises(ops.OpsError):ops.build_release(self.source,self.source/'assets'/'out','1')
    def test_stage_is_immutable_and_preserves_private_state(self):
        archive,target,manifest=self.stage('1');state=self.root/'state';state.mkdir();private=state/'home-location.json';private.write_text('PRIVATE-SENTINEL')
        with self.assertRaises(ops.OpsError):ops.stage_release(archive,self.root)
        self.assertEqual(private.read_text(),'PRIVATE-SENTINEL');self.assertFalse((self.root/'current').exists())
        self.assertEqual(ops.verify_directory(target)['version'],'1')
    def test_tampered_sha_and_staged_file_fail(self):
        archive,target,manifest=self.stage('1')
        with self.assertRaises(ops.OpsError):ops.inspect_archive(archive,expected_sha256='0'*64)
        file=target/'app'/'runtime'/'companion.py';file.chmod(0o644);file.write_text('tampered')
        with self.assertRaises(ops.OpsError):self.activate('1')
        self.assertEqual(self.actions,[])
    def test_traversal_links_duplicate_missing_and_payload_corruption_rejected(self):
        archive,target,manifest=self.stage('1')
        def extra(name,kind=None):
            def mutate(members):
                item=tarfile.TarInfo(name);item.size=0
                if kind:item.type=kind;item.linkname='/outside'
                return members+[(item,b'')]
            return mutate
        mutations=[extra('../outside'),extra('/outside'),extra('app/assets/link.svg',tarfile.SYMTYPE),extra('app/assets/hard.svg',tarfile.LNKTYPE),lambda m:m+[m[-1]],lambda m:m[:-1],lambda m:[(h,(b'X'*len(b) if i==1 else b)) for i,(h,b) in enumerate(m)]]
        for index,mutation in enumerate(mutations):
            bad=self.mutate_archive(archive,'bad'+str(index)+'.tgz',mutation)
            with self.subTest(index=index),self.assertRaises(ops.OpsError):ops.inspect_archive(bad)
        self.assertFalse((self.base/'outside').exists())
    def test_normal_activation_and_rollback_preserve_state(self):
        self.stage('1');self.stage('2');self.activate('1');self.activate('2')
        self.assertEqual(ops.pointer_version(self.root,'previous'),'1')
        ops.rollback_release(self.root,service_fn=self.service,ready_fn=self.ready)
        self.assertEqual(ops.pointer_version(self.root,'current'),'1');self.assertEqual(ops.pointer_version(self.root,'previous'),'2')
    def test_failed_readiness_restores_original_pointers(self):
        self.stage('1');self.stage('2');self.stage('3');self.activate('1');self.activate('2')
        def failing(url,manifest):
            if manifest['version']=='3':raise ops.OpsError('simulated mismatch')
            return self.ready(url,manifest)
        with self.assertRaisesRegex(ops.OpsError,'original pointers restored'):ops.activate_release(self.root,'3',service_fn=self.service,ready_fn=failing)
        self.assertEqual(ops.pointer_version(self.root,'current'),'2');self.assertEqual(ops.pointer_version(self.root,'previous'),'1')
    def test_pointer_sync_failures_are_in_rollback_transaction(self):
        self.stage('1');self.stage('2');self.stage('3');self.activate('1');self.activate('2')
        real=ops.sync_directory
        for failure_at in (1,2):
            calls=0
            def fail_once(path):
                nonlocal calls
                if Path(path).resolve()==self.root.resolve():
                    calls+=1
                    if calls==failure_at:raise OSError('injected directory sync failure')
                return real(path)
            with self.subTest(failure_at=failure_at),mock.patch.object(ops,'sync_directory',side_effect=fail_once):
                with self.assertRaisesRegex(ops.OpsError,'original pointers restored'):self.activate('3')
            self.assertEqual(ops.pointer_version(self.root,'current'),'2');self.assertEqual(ops.pointer_version(self.root,'previous'),'1')
    def test_first_failed_activation_removes_pointer_and_stops_service(self):
        self.stage('1')
        def fail(*args):raise ops.OpsError('not ready')
        with self.assertRaises(ops.OpsError):ops.activate_release(self.root,'1',service_fn=self.service,ready_fn=fail)
        self.assertIsNone(ops.pointer_version(self.root,'current'));self.assertIsNone(ops.pointer_version(self.root,'previous'))
        self.assertEqual(self.actions[-1][1],'stop')
    def test_unsafe_pointer_and_concurrent_operation_refused(self):
        self.stage('1');(self.root/'current').symlink_to('/tmp/not-a-release')
        with self.assertRaises(ops.OpsError):self.activate('1')
        (self.root/'current').unlink()
        with ops.release_lock(self.root):
            with self.assertRaises(ops.OpsError):self.activate('1')
    def test_manifest_duplicate_keys_refused(self):
        with self.assertRaises(ops.OpsError):ops.parse_manifest(b'{"app":"sky-deck","app":"other"}')
    def test_process_version_and_static_identity_must_agree(self):
        identity={'app':ops.APP,'version':'2','buildId':'a'*64}
        wrong={'status':'ok','bind':'127.0.0.1','version':'1'}
        with mock.patch.object(ops,'get_local_json',side_effect=[wrong,identity]):
            with self.assertRaisesRegex(ops.OpsError,'Process version'):ops.health_once('http://127.0.0.1:8765/api/health',identity)
        correct=dict(wrong,version='2')
        with mock.patch.object(ops,'get_local_json',side_effect=[correct,identity]):self.assertEqual(ops.health_once('http://127.0.0.1:8765/api/health',identity)['release'],'2')
        with self.assertRaises(ops.OpsError):ops.local_url('http://example.com/api/health')
        with self.assertRaises(ops.OpsError):ops.local_url('http://localhost:8765/api/health')
    def test_launcher_overrides_inherited_version_and_pins_static_path(self):
        manifest={'version':'2'};app=self.base/'releases'/'2'/'app'
        with mock.patch.object(run_companion,'paths',return_value=(self.root,self.base/'private',app,manifest,Path(sys.executable),8765)),mock.patch.object(run_companion.os,'geteuid',return_value=1000),mock.patch.dict(os.environ,{'SKY_DECK_RELEASE_VERSION':'old','PYTHONPATH':'unsafe'}),mock.patch.object(run_companion.os,'execve',side_effect=RuntimeError('captured')) as execute:
            with self.assertRaises(RuntimeError):run_companion.main()
            environment=execute.call_args.args[2]
            self.assertEqual(environment['SKY_DECK_RELEASE_VERSION'],'2');self.assertEqual(environment['SKY_DECK_STATIC_DIR'],str(app));self.assertNotIn('PYTHONPATH',environment)

class PublicAssetCoverage(unittest.TestCase):
    def test_source_references_are_in_release_inventory(self):
        app=Path(__file__).resolve().parent.parent;data=ops.source_snapshot(app);required=set()
        for path in [app/'sky-deck-demo.html',app/'assets'/'ambient.js']:
            required.update(re.findall(r'assets/[A-Za-z0-9_./-]+\.(?:json|js|css|svg|jpg|jpeg|png|gif|webp|webm|ogv|ogg|mp4|woff2?|ttf)\b',path.read_text()))
        css=(app/'assets'/'ambient.css').read_text()
        for ref in re.findall(r"url\(['\"]?([^)'\"]+)",css):
            if not ref.startswith(('data:','http:','https:')):required.add((Path('assets')/ref.split('?')[0]).as_posix())
        def values(value):
            if isinstance(value,str):yield value
            elif isinstance(value,dict):
                for child in value.values():yield from values(child)
            elif isinstance(value,list):
                for child in value:yield from values(child)
        for file in (app/'assets').rglob('*.json'):
            for ref in values(json.loads(file.read_text())):
                if ref.startswith('assets/') and (app/ref).is_file():required.add(ref)
                elif '/' not in ref and (app/'assets'/ref).is_file():required.add('assets/'+ref)
        required.add('assets/goes19-southeast-geocolor-snapshot.jpg')
        missing=sorted(ref for ref in required if 'app/'+ref not in data)
        self.assertEqual(missing,[],'Public static references must survive packaging.')

if __name__=='__main__':unittest.main()
