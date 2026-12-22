#!/usr/bin/env python3
"""Optional desktop-user Chromium launch after exact-release loopback health."""
from pathlib import Path
import os
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import skydeck_ops as ops
from run_companion import paths

def main():
    if hasattr(os,'geteuid') and os.geteuid()==0: raise ops.OpsError('Never launch the kiosk browser as root.')
    root,state,app,manifest,python,port=paths()
    if not (os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')): raise ops.OpsError('Start within a configured graphical desktop user session.')
    chromium=Path(os.environ.get('SKY_DECK_CHROMIUM',''))
    if not chromium.is_absolute() or not chromium.is_file() or not os.access(chromium,os.X_OK): raise ops.OpsError('Set SKY_DECK_CHROMIUM to the installed Chromium executable.')
    ops.wait_ready('http://127.0.0.1:'+str(port)+'/api/health',manifest)
    profile=state/'browser-profile';cache=state/'browser-cache'
    profile.mkdir(mode=0o700,exist_ok=True);cache.mkdir(mode=0o700,exist_ok=True)
    argv=[str(chromium),'--kiosk','--no-first-run','--user-data-dir='+str(profile),'--disk-cache-dir='+str(cache),'--disk-cache-size=67108864','http://127.0.0.1:'+str(port)+'/sky-deck-demo.html']
    os.execve(str(chromium),argv,os.environ.copy())

if __name__=='__main__':
    try: main()
    except (ops.OpsError,OSError,ValueError) as exc: raise SystemExit('Sky Deck kiosk: '+str(exc))
