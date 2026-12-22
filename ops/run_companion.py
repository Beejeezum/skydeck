#!/usr/bin/env python3
"""Pin one verified release and its separately provisioned Python environment."""
from pathlib import Path
import os
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import skydeck_ops as ops

def paths():
    values={}
    for key in ('SKY_DECK_ROOT','SKY_DECK_STATE_DIR','SKY_DECK_ENVS_DIR'):
        raw=os.environ.get(key,'')
        if not raw or not Path(raw).expanduser().is_absolute(): raise ops.OpsError(key+' must be an explicit absolute path.')
        values[key]=Path(raw).expanduser().resolve()
    root=values['SKY_DECK_ROOT'];state=values['SKY_DECK_STATE_DIR'];app=Path(__file__).resolve().parent.parent;release=app.parent
    if release.parent!=root/'releases': raise ops.OpsError('Launcher must run from a staged release inside the configured root.')
    if root/'releases'==state or root/'releases' in state.parents: raise ops.OpsError('Private state must be outside releases/static content.')
    manifest=ops.verify_directory(release)
    python=ops.environment_python(root,manifest,values['SKY_DECK_ENVS_DIR'])
    port=int(os.environ.get('SKY_DECK_PORT','8765'))
    if not 1<=port<=65535: raise ops.OpsError('Invalid local port.')
    state.mkdir(parents=True,exist_ok=True,mode=0o700)
    if state.stat().st_mode&0o077: raise ops.OpsError('Private state must have permissions0700.')
    if not (state/'home-location.json').is_file(): raise ops.OpsError('Private home-location.json has not been provisioned.')
    return root,state,app,manifest,python,port

def main():
    if hasattr(os,'geteuid') and os.geteuid()==0: raise ops.OpsError('Run the companion as the dedicated desktop user, not root.')
    root,state,app,manifest,python,port=paths();environment=os.environ.copy()
    environment.pop('PYTHONPATH',None);environment.pop('PYTHONHOME',None)
    environment.update(SKY_DECK_ROOT=str(root),SKY_DECK_STATE_DIR=str(state),SKY_DECK_STATIC_DIR=str(app),SKY_DECK_PORT=str(port),SKY_DECK_RELEASE_VERSION=manifest['version'],PYTHONDONTWRITEBYTECODE='1',PYTHONNOUSERSITE='1',PYTHONUNBUFFERED='1')
    os.execve(str(python),[str(python),str(app/'runtime'/'companion.py')],environment)

if __name__=='__main__':
    try: main()
    except (ops.OpsError,OSError,ValueError) as exc: raise SystemExit('Sky Deck startup: '+str(exc))
