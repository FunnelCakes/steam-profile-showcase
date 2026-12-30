"""Capture a locally generated, self-contained preview with an existing Chrome/Edge."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def locate():
    for name in ('chrome','msedge','chromium','google-chrome','chromium-browser'):
        exe = shutil.which(name)
        if exe:
            return exe
    folders = [os.getenv(k) for k in ('PROGRAMFILES','PROGRAMFILES(X86)','LOCALAPPDATA')]
    for folder in filter(None,folders):
        for app in ('Google/Chrome/Application/chrome.exe','Microsoft/Edge/Application/msedge.exe'):
            if (Path(folder)/app).is_file():
                return str(Path(folder)/app)
    raise SystemExit('No supported browser located. Pass --browser or open preview.html manually.')


def capture(args):
    folder = args.folder.resolve(strict=True)
    data = (folder/'preview.html').read_bytes()
    review = json.loads((folder/'review.json').read_text(encoding='utf-8'))
    if hashlib.sha256(data).hexdigest()!=review['preview_sha256']:
        raise ValueError('Preview changed. Rebuild first.')
    if args.out.suffix.lower()!='.png':
        raise ValueError('Choose a .png screenshot path')
    args.out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=str(folder.parent),prefix='.capture-') as tmp:
        shot = Path(tmp).resolve()/'screen.png'
        cmd = [str(args.browser or locate()),'--headless=new','--no-first-run',
               '--disable-background-networking','--disable-sync','--disable-extensions',
               '--no-default-browser-check','--user-data-dir='+str(Path(tmp).resolve()/'profile'),
               '--window-size='+args.size,'--virtual-time-budget=3000',
               '--screenshot='+str(shot),(folder/'preview.html').as_uri()]
        subprocess.run(cmd,timeout=65,check=True,stdout=subprocess.DEVNULL,
                       stderr=subprocess.PIPE,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        result = shot.read_bytes()
        if not result.startswith(b'\x89PNG'):
            raise ValueError('Invalid screenshot')
        with args.out.open('xb') as f:
            f.write(result)
    print('Local screenshot. Inspect media loading before showing:',args.out)


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--browser',type=Path,help='Existing Chromium-based browser executable')
    p.add_argument('--size',default='1680,1200',help='Window width,height')
    capture(p.parse_args())
