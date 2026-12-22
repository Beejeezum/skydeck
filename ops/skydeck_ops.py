#!/usr/bin/env python3
"""Local release packaging, safe extraction and health-checked activation. Stdlib only."""
from __future__ import annotations
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import gzip
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tarfile
import tempfile
import time
import urllib.parse
import urllib.request
import uuid

APP='sky-deck'
MAX_BYTES=512*1024*1024
MAX_FILES=10000
VERSION_RE=re.compile(r'^[0-9][A-Za-z0-9._-]{0,63}$')
SHA_RE=re.compile(r'^[0-9a-f]{64}$')
EXCLUDED_DIRS={'.git','.venv','venv','envs','work','private','state','config','cache','caches','logs','dist','__pycache__','astro-cache','map-cache','nasa-cache','naip-cache','node_modules'}
ASSET_SUFFIXES={'.js','.css','.svg','.json','.geojson','.txt','.md','.woff','.woff2','.ttf','.jpg','.jpeg','.png','.gif','.webp','.mp4','.webm','.ogv','.ogg'}
class OpsError(RuntimeError): pass

def version_value(value):
    if not isinstance(value,str) or not VERSION_RE.fullmatch(value) or '..' in value:
        raise OpsError('Version must start with a digit and use letters, digits, dot, _ or -.')
    return value

def sha(data): return hashlib.sha256(data).hexdigest()
def json_bytes(value): return (json.dumps(value,indent=2,sort_keys=True)+'\n').encode()

def safe_name(value):
    if not isinstance(value,str) or not value or '\\' in value or '\x00' in value or ':' in value:
        raise OpsError('Invalid archive path.')
    if PurePosixPath(value).is_absolute() or any(p in ('','.','..') for p in value.split('/')):
        raise OpsError('Archive path escapes the release.')
    return value

def excluded(relative):
    name=relative.name.lower()
    return (any(p.lower() in EXCLUDED_DIRS or p.startswith('.') for p in relative.parts)
            or name in {'home-location.json','runtime.env','release.json'}
            or name in {'iss_elements-snapshot.json','dashboard-example.json','dashboard-map-example.json','dashboard-spotting-example.json'}
            or name.endswith(('.log','.pyc','.pyo','.pem','.key','.tar.gz','.sha256')))

def selected(relative):
    if excluded(relative): return False
    if len(relative.parts)==1: return relative.name in {'sky-deck-demo.html','index.html'}
    category=relative.parts[0]
    if category=='assets': return relative.suffix.lower() in ASSET_SUFFIXES or relative.name.upper().startswith('LICENSE')
    if category=='runtime': return relative.suffix.lower() in {'.py','.md'} or relative.name=='requirements.txt'
    if category=='tests': return relative.suffix.lower() in {'.py','.js','.cjs','.json','.txt','.md'}
    if category=='ops': return relative.suffix.lower() in {'.py','.md','.service','.timer','.example','.conf','.txt'}
    return False

def source_snapshot(source):
    source=Path(source).resolve(strict=True); data={}
    for directory,subdirs,files in os.walk(source,followlinks=False):
        parent=Path(directory); kept=[]
        for name in sorted(subdirs):
            child=parent/name; relative=child.relative_to(source)
            if excluded(relative): continue
            if child.is_symlink():
                if relative.parts[0] in {'assets','runtime','ops','tests'}: raise OpsError('Symlink in selected source tree: '+relative.as_posix())
                continue
            if relative.parts[0] in {'assets','runtime','ops','tests'}: kept.append(name)
        subdirs[:]=kept
        for name in sorted(files):
            file=parent/name; relative=file.relative_to(source)
            if not selected(relative): continue
            if file.is_symlink() or not file.is_file(): raise OpsError('Only regular source files may be packaged: '+relative.as_posix())
            data['app/'+relative.as_posix()]=file.read_bytes()
    if not {'app/sky-deck-demo.html','app/runtime/companion.py','app/runtime/requirements.txt'}<=data.keys(): raise OpsError('Source lacks its frontend or runtime.')
    if len(data)>MAX_FILES or sum(map(len,data.values()))>MAX_BYTES: raise OpsError('Release exceeds package budget.')
    return data

def build_release(source,output,version):
    version=version_value(version)
    source=Path(source).resolve();output=Path(output).resolve()
    if output==source or source in output.parents: raise OpsError('Keep release artifacts outside the source tree.')
    data=source_snapshot(source)
    inventory=[{'path':p,'size':len(b),'sha256':sha(b)} for p,b in sorted(data.items())]
    identity={'app':APP,'version':version,'buildId':sha(json_bytes(inventory))}
    data['app/release.json']=json_bytes(identity)
    manifest=dict(identity,schemaVersion=1,createdAt=datetime.now(timezone.utc).isoformat(timespec='seconds'),requirementsSha256=sha(data['app/runtime/requirements.txt']),totalBytes=sum(map(len,data.values())),files=[{'path':p,'size':len(b),'sha256':sha(b),'mode':0o444} for p,b in sorted(data.items())])
    output=Path(output).resolve();output.mkdir(parents=True,exist_ok=True)
    archive=output/('sky-deck-'+version+'.tar.gz')
    if archive.exists(): raise OpsError('Archive exists; use a new version or output directory.')
    fd,temporary=tempfile.mkstemp(prefix='.release-',dir=output)
    try:
        with os.fdopen(fd,'wb') as raw,gzip.GzipFile(filename='',mode='wb',fileobj=raw,mtime=0) as compressed:
            with tarfile.open(fileobj=compressed,mode='w',format=tarfile.PAX_FORMAT) as tar:
                for name,body in [('manifest.json',json_bytes(manifest)),*sorted(data.items())]:
                    info=tarfile.TarInfo(name);info.size=len(body);info.mode=0o444;info.mtime=info.uid=info.gid=0;info.uname=info.gname=''
                    tar.addfile(info,io.BytesIO(body))
        os.link(temporary,archive)
        with Path(str(archive)+'.sha256').open('x') as sidecar: sidecar.write(sha(archive.read_bytes())+'  '+archive.name+'\n')
        with Path(str(archive)+'.manifest.json').open('xb') as sidecar: sidecar.write(json_bytes(manifest))
    finally: Path(temporary).unlink(missing_ok=True)
    return archive,manifest

def parse_manifest(body):
    def unique(pairs):
        result={}
        for key,value in pairs:
            if key in result: raise OpsError('Duplicate manifest key.')
            result[key]=value
        return result
    try: value=json.loads(body,object_pairs_hook=unique)
    except (ValueError,UnicodeError) as exc: raise OpsError('Invalid manifest JSON.') from exc
    if not isinstance(value,dict) or value.get('app')!=APP or value.get('schemaVersion')!=1: raise OpsError('Unsupported manifest.')
    version_value(value.get('version',''))
    if not SHA_RE.fullmatch(str(value.get('buildId',''))): raise OpsError('Invalid build identity.')
    records=value.get('files')
    if not isinstance(records,list) or not 1<=len(records)<=MAX_FILES: raise OpsError('Invalid file inventory.')
    seen=set();total=0
    for record in records:
        if not isinstance(record,dict): raise OpsError('Invalid inventory record.')
        name=safe_name(record.get('path'))
        if not name.startswith('app/') or name in seen: raise OpsError('Unexpected/duplicate inventory path.')
        if name!='app/release.json' and not selected(Path(name).relative_to('app')): raise OpsError('File outside public allowlist.')
        size=record.get('size')
        if isinstance(size,bool) or not isinstance(size,int) or size<0: raise OpsError('Invalid file size.')
        if not SHA_RE.fullmatch(str(record.get('sha256',''))) or record.get('mode')!=0o444: raise OpsError('Invalid integrity/mode record.')
        seen.add(name);total+=size
    if total>MAX_BYTES or value.get('totalBytes')!=total: raise OpsError('Invalid unpacked-size budget.')
    required={'app/release.json','app/sky-deck-demo.html','app/runtime/companion.py','app/runtime/requirements.txt','app/ops/run_companion.py','app/ops/skydeck_ops.py'}
    if not required<=seen: raise OpsError('Release lacks identity or entrypoints.')
    requirement=next(r for r in records if r['path']=='app/runtime/requirements.txt')
    if value.get('requirementsSha256')!=requirement['sha256']: raise OpsError('Dependency identity mismatch.')
    inventory=[{k:r[k] for k in ('path','size','sha256')} for r in records if r['path']!='app/release.json']
    if sha(json_bytes(sorted(inventory,key=lambda r:r['path'])))!=value['buildId']: raise OpsError('Build identity mismatch.')
    return value

def inspect_archive(archive,destination=None,expected_sha256=None):
    archive=Path(archive)
    if expected_sha256 is not None:
        if not SHA_RE.fullmatch(expected_sha256) or sha(archive.read_bytes())!=expected_sha256: raise OpsError('Archive SHA-256 mismatch.')
    destination=Path(destination) if destination is not None else None
    seen=set();manifest=None;inventory={};identity=None
    try:
        with tarfile.open(archive,'r:gz') as tar:
            for index,member in enumerate(tar):
                name=safe_name(member.name)
                if index>MAX_FILES or name in seen or not member.isreg() or member.issparse(): raise OpsError('Duplicate, special, linked or excessive member.')
                seen.add(name)
                if index==0:
                    if name!='manifest.json' or member.size>1024*1024: raise OpsError('Manifest must be first and bounded.')
                    body=tar.extractfile(member).read();manifest=parse_manifest(body);inventory={r['path']:r for r in manifest['files']}
                    if destination is not None:
                        (destination/'manifest.json').write_bytes(body);(destination/'manifest.json').chmod(0o444)
                    continue
                record=inventory.get(name)
                if record is None or member.size!=record['size']: raise OpsError('Unexpected member or size mismatch.')
                stream=tar.extractfile(member);digest=hashlib.sha256();size=0;capture=bytearray();target=None
                if destination is not None:
                    target=destination/name;target.parent.mkdir(parents=True,exist_ok=True)
                with (target.open('xb') if target is not None else io.BytesIO()) as output:
                    while True:
                        chunk=stream.read(1024*1024)
                        if not chunk: break
                        size+=len(chunk)
                        if size>record['size']: raise OpsError('Member exceeds size.')
                        digest.update(chunk);output.write(chunk)
                        if name=='app/release.json':
                            if size>4096: raise OpsError('Identity too large.')
                            capture.extend(chunk)
                if size!=record['size'] or digest.hexdigest()!=record['sha256']: raise OpsError('Integrity mismatch: '+name)
                if target is not None: target.chmod(0o444)
                if name=='app/release.json': identity=json.loads(capture)
    except (tarfile.TarError,EOFError,ValueError,UnicodeError) as exc: raise OpsError('Invalid release archive.') from exc
    if manifest is None or seen!={'manifest.json',*inventory}: raise OpsError('Incomplete archive inventory.')
    if identity!={k:manifest[k] for k in ('app','version','buildId')}: raise OpsError('Release identity mismatch.')
    return manifest

def runtime_root(value):
    path=Path(value).expanduser()
    if not path.is_absolute() or path.is_symlink(): raise OpsError('Root must be absolute and not a symlink.')
    path.mkdir(parents=True,exist_ok=True);root=path.resolve();releases=root/'releases'
    if releases.is_symlink(): raise OpsError('Releases directory must not be a symlink.')
    releases.mkdir(exist_ok=True)
    return root

@contextmanager
def release_lock(root):
    fd=os.open(root/'.ops.lock',os.O_RDWR|os.O_CREAT|getattr(os,'O_NOFOLLOW',0),0o600)
    try:
        try: fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as exc: raise OpsError('Another release operation is running.') from exc
        yield
    finally: fcntl.flock(fd,fcntl.LOCK_UN);os.close(fd)

def stage_release(archive,root,expected_sha256=None):
    root=runtime_root(root)
    with release_lock(root):
        manifest=inspect_archive(archive,expected_sha256=expected_sha256);target=root/'releases'/manifest['version']
        if target.exists() or target.is_symlink(): raise OpsError('Version exists; releases are never overwritten.')
        temporary=Path(tempfile.mkdtemp(prefix='.staging-',dir=root/'releases'))
        try:
            inspect_archive(archive,temporary,expected_sha256)
            for file in temporary.rglob('*'):
                if file.is_file():
                    with file.open('rb') as handle: os.fsync(handle.fileno())
            for directory in sorted((p for p in temporary.rglob('*') if p.is_dir()),key=lambda p:len(p.parts),reverse=True): sync_directory(directory)
            sync_directory(temporary);os.rename(temporary,target);sync_directory(root/'releases')
        finally:
            if temporary.exists(): shutil.rmtree(temporary)
    return target,manifest

def verify_directory(release):
    release=Path(release)
    if (release/'manifest.json').is_symlink(): raise OpsError('Manifest must not be a symlink.')
    if release.is_symlink(): raise OpsError('Release must be a real directory.')
    manifest=parse_manifest((release/'manifest.json').read_bytes());expected={r['path']:r for r in manifest['files']};found=set()
    for path in release.rglob('*'):
        if path.is_symlink(): raise OpsError('Symlink in staged release.')
        if not path.is_file(): continue
        relative=path.relative_to(release).as_posix()
        if relative=='manifest.json': continue
        record=expected.get(relative)
        if record is None or path.stat().st_size!=record['size'] or sha(path.read_bytes())!=record['sha256']: raise OpsError('Staged release integrity mismatch.')
        found.add(relative)
    if found!=set(expected): raise OpsError('Staged release is incomplete.')
    return manifest

def sync_directory(path):
    fd=os.open(path,os.O_RDONLY|getattr(os,'O_DIRECTORY',0))
    try: os.fsync(fd)
    finally: os.close(fd)

def pointer_version(root,name):
    path=root/name
    if not path.is_symlink():
        if path.exists(): raise OpsError(name+' must be a symlink, not a real file/directory.')
        return None
    target=os.readlink(path)
    parts=PurePosixPath(target).parts
    if len(parts)!=2 or parts[0]!='releases': raise OpsError('Unsafe '+name+' target.')
    version=version_value(parts[1])
    if target!='releases/'+version or not (root/'releases'/version).is_dir() or (root/'releases'/version).is_symlink(): raise OpsError('Invalid '+name+' release.')
    return version

def set_pointer(root,name,version):
    path=root/name
    if path.exists() and not path.is_symlink(): raise OpsError('Refusing to replace real '+name+' path.')
    if version is None:
        path.unlink(missing_ok=True);sync_directory(root);return
    temporary=root/('.'+name+'-'+uuid.uuid4().hex)
    try:
        temporary.symlink_to('releases/'+version,target_is_directory=True)
        os.replace(temporary,path);sync_directory(root)
    finally: temporary.unlink(missing_ok=True)

def environment_python(root,manifest,envs_dir=None):
    envs=Path(envs_dir) if envs_dir else root/'envs'
    if not envs.is_absolute(): raise OpsError('Environment directory must be absolute.')
    python=envs/manifest['requirementsSha256']/'bin'/'python'
    if not python.is_file() or not os.access(python,os.X_OK): raise OpsError('Provision and validate the release-specific Python environment first: '+str(python))
    return python

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def local_url(value):
    parsed=urllib.parse.urlsplit(value)
    if parsed.scheme!='http' or parsed.hostname!='127.0.0.1' or parsed.username or parsed.password or parsed.query or parsed.fragment: raise OpsError('Health URL must be plain HTTP on literal127.0.0.1, without credentials/query.')
    try: port=parsed.port
    except ValueError as exc: raise OpsError('Invalid health port.') from exc
    if port is not None and not 1<=port<=65535: raise OpsError('Invalid health port.')
    return parsed

def get_local_json(url,timeout=2):
    local_url(url)
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    with opener.open(urllib.request.Request(url,headers={'Accept':'application/json'}),timeout=timeout) as response:
        if response.status!=200 or 'application/json' not in response.headers.get('Content-Type',''): raise OpsError('Health endpoint did not return JSON200.')
        body=response.read(1024*1024+1)
        if len(body)>1024*1024: raise OpsError('Local response exceeds budget.')
        value=json.loads(body)
    if not isinstance(value,dict): raise OpsError('Local response must be an object.')
    return value

def health_once(url,identity=None,check_data=False):
    parsed=local_url(url);health=get_local_json(url)
    if health.get('bind')!='127.0.0.1': raise OpsError('Unexpected companion bind contract.')
    if health.get('status') not in {'ok','ready'}: raise OpsError('Companion is not ready.')
    base=urllib.parse.urlunsplit((parsed.scheme,parsed.netloc,'','',''))
    release=get_local_json(base+'/release.json')
    if release.get('app')!=APP: raise OpsError('Unexpected application identity.')
    if health.get('version')!=release.get('version'): raise OpsError('Process version differs from served release.')
    if identity and any(release.get(k)!=identity.get(k) for k in ('app','version','buildId')): raise OpsError('Running release identity differs from target.')
    result={'health':'ok','release':release.get('version'),'sources':{}}
    if check_data:
        dashboard=get_local_json(base+'/api/dashboard')
        if not {'weather','aircraft','sky','sourceStatus'}<=dashboard.keys() or not isinstance(dashboard['sourceStatus'],dict): raise OpsError('Dashboard contract changed.')
        for name in ('weather','aircraft','sky'):
            status=dashboard['sourceStatus'].get(name,{})
            state=status.get('status') if isinstance(status,dict) else None
            result['sources'][name]=state
        if any(v not in {'current','cached'} for v in result['sources'].values()): raise OpsError('One or more core source feeds are stale/unavailable: '+json.dumps(result['sources'],sort_keys=True))
    return result

def wait_ready(url,identity,timeout=35):
    deadline=time.monotonic()+timeout;last='Not ready'
    while time.monotonic()<deadline:
        try: return health_once(url,identity)
        except (OSError,ValueError,OpsError) as exc: last=str(exc)
        time.sleep(.25)
    raise OpsError('Readiness timeout: '+last)

def service_action(unit,action):
    if not re.fullmatch(r'skydeck-[a-z0-9_.@-]+\.service',unit): raise OpsError('Expected a skydeck-*.service user unit.')
    subprocess.run(['/usr/bin/systemctl','--user',action,unit],check=True,timeout=35)

def activate_release(root,version,envs_dir=None,unit='skydeck-companion.service',health_url='http://127.0.0.1:8765/api/health',service_fn=None,ready_fn=None,_rollback=False):
    root=runtime_root(root);version=version_value(version) if not _rollback else None;local_url(health_url)
    if not re.fullmatch(r'skydeck-[a-z0-9_.@-]+\.service',unit): raise OpsError('Invalid user service unit.')
    service_fn=service_fn or service_action;ready_fn=ready_fn or wait_ready
    with release_lock(root):
        if _rollback:
            version=pointer_version(root,'previous')
            if version is None: raise OpsError('No previous release is recorded.')
        target=root/'releases'/version;manifest=verify_directory(target)
        if manifest['version']!=version: raise OpsError('Directory and manifest versions differ.')
        environment_python(root,manifest,envs_dir)
        old=pointer_version(root,'current');old_previous=pointer_version(root,'previous')
        if version==old: raise OpsError('Release is already current; use check or restart the service explicitly.')
        try:
            set_pointer(root,'previous',old);set_pointer(root,'current',version)
            service_fn(unit,'restart');ready_fn(health_url,manifest)
        except Exception as exc:
            errors=[]
            for name,original in (('current',old),('previous',old_previous)):
                try:
                    if pointer_version(root,name)!=original: set_pointer(root,name,original)
                except Exception as restore_exc: errors.append(name+': '+str(restore_exc))
            try:
                current_restored=pointer_version(root,'current')==old
                if current_restored and old:
                    service_fn(unit,'restart');ready_fn(health_url,verify_directory(root/'releases'/old))
                else: service_fn(unit,'stop')
            except Exception as recovery_exc: errors.append('service: '+str(recovery_exc))
            message='Activation failed: '+str(exc)
            message+='; original pointers restored' if not errors else '; recovery requires attention: '+'; '.join(errors)
            raise OpsError(message) from exc
        return {'current':version,'previous':old,'activatedAt':datetime.now(timezone.utc).isoformat(timespec='seconds')}

def rollback_release(root,**kwargs):
    return activate_release(root,None,_rollback=True,**kwargs)

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);commands=parser.add_subparsers(dest='command',required=True)
    build=commands.add_parser('build');build.add_argument('--source',default=str(Path(__file__).resolve().parent.parent));build.add_argument('--output',required=True);build.add_argument('--version',required=True)
    verify=commands.add_parser('verify');verify.add_argument('archive');verify.add_argument('--sha256')
    install=commands.add_parser('install',help='Verify and stage only; does not switch or restart.');install.add_argument('archive');install.add_argument('--root',required=True);install.add_argument('--sha256')
    for name in ('activate','rollback'):
        command=commands.add_parser(name)
        if name=='activate': command.add_argument('version')
        command.add_argument('--root',required=True);command.add_argument('--envs-dir');command.add_argument('--unit',default='skydeck-companion.service');command.add_argument('--health-url',default='http://127.0.0.1:'+os.environ.get('SKY_DECK_PORT','8765')+'/api/health')
    status=commands.add_parser('status');status.add_argument('--root',required=True)
    check=commands.add_parser('check');check.add_argument('--health-url',default='http://127.0.0.1:'+os.environ.get('SKY_DECK_PORT','8765')+'/api/health');check.add_argument('--data',action='store_true')
    args=parser.parse_args(argv)
    try:
        if args.command=='build':
            archive,manifest=build_release(args.source,args.output,args.version);result={'archive':str(archive),'version':manifest['version'],'files':len(manifest['files']),'requirementsSha256':manifest['requirementsSha256']}
        elif args.command=='verify':
            manifest=inspect_archive(args.archive,expected_sha256=args.sha256);result={'verified':True,'version':manifest['version'],'files':len(manifest['files'])}
        elif args.command=='install':
            target,manifest=stage_release(args.archive,args.root,args.sha256);result={'staged':str(target),'version':manifest['version'],'activated':False,'requirementsSha256':manifest['requirementsSha256']}
        elif args.command in ('activate','rollback'):
            kwargs={k:getattr(args,k) for k in ('envs_dir','unit','health_url')}
            result=activate_release(args.root,args.version,**kwargs) if args.command=='activate' else rollback_release(args.root,**kwargs)
        elif args.command=='status':
            root=runtime_root(args.root);result={name:pointer_version(root,name) for name in ('current','previous')}
        else: result=health_once(args.health_url,check_data=args.data)
        print(json.dumps(result,indent=2,sort_keys=True));return 0
    except (OpsError,OSError,ValueError,subprocess.SubprocessError) as exc:
        parser.exit(1,'Sky Deck ops: '+str(exc)+'\n')

if __name__=='__main__': raise SystemExit(main())
