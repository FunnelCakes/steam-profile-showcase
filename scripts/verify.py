"""Local integrity + optional measured profile comparison. Never approves or deploys."""
import argparse
import json
from pathlib import Path
from render import facts, provenance, sha


def check(report, recipe, expected=None):
    result = json.loads(report.read_text(encoding='utf-8-sig'))
    code = sha(report)[:12]
    print('Review ID:',code)
    if expected and code != expected:
        raise ValueError('This is not the version shown to the user')
    if result.get('schema')!=1 or result.get('state')!='preview_only':
        raise ValueError('Unknown review format')
    cfg = json.loads(recipe.read_text(encoding='utf-8-sig'))
    if result['inputs']!=provenance(cfg,recipe.parent,recipe):
        raise ValueError('Recipe or original inputs changed. Prepare a new preview')
    if sha(report.parent/'preview.html')!=result['preview_sha256']:
        raise ValueError('Preview changed')
    geom = result['geometry']
    anim = result['mode']=='animated'
    files = result['files']
    names = ['main'] if geom['layout']=='featured' else ['main','right']
    if len(files)!=len(names) or len(geom['cuts'])!=len(names):
        raise ValueError('Invalid number of files')
    for item, key, cut in zip(files,names,geom['cuts']):
        path = report.parent/(key+('.gif' if anim else '.png'))
        actual = facts(path,(cut[2],geom['height']),anim,cfg.get('max_bytes',5000000))
        actual['size'] = list(actual['size'])
        if actual!=item:
            raise ValueError('Artwork changed: '+path.name)
    if files[0]['delays_ms']!=files[-1]['delays_ms']:
        raise ValueError('Split frame timing mismatch')
    print('Local files match. User approval and rights must be checked separately.')
    return geom


def compare(geom, measured, index):
    rows = measured['candidates']
    if index is None:
        if len(rows)!=1:
            raise ValueError('Locate the artwork with --index (zero-based) in candidates')
        index = 0
    if not 0<=index<len(rows):
        raise ValueError('No such artwork candidate')
    row = rows[index]
    issues = []
    def need(key, actual, expected, tolerance=.51):
        if (not isinstance(actual,(list,tuple)) or len(actual)!=len(expected)
            or any(not isinstance(a,(float,int)) or abs(a-b)>tolerance for a,b in zip(actual,expected))):
            issues.append('%s expected %s, observed %s'%(key,expected,actual))
    need('origin',row.get('origin'),geom['origin'])
    need('background_size',row.get('background_size'),geom['background_size'])
    split = geom['layout']=='split'
    if row.get('kind')!=('paired' if split else 'single'):
        issues.append('Layout type differs or is unknown')
    if split:
        need('gap, dy',[row.get('gap'),row.get('dy')],[geom['gap'],0])
    images = [row['main']]+row.get('side',[])
    if len(images)!=len(geom['cuts']):
        issues.append('Unexpected number of visible images. Check viewport and side slots')
    for obj,(key,x,w) in zip(images,geom['cuts']):
        size = [w,geom['height']]
        need(key+' CSS',obj['rect'][2:],size)
        if obj.get('paint'):
            need(key+' paint',obj['paint'],obj['rect'])
        else:
            issues.append(key+' paint unknown')
        native = obj.get('natural')
        if native != size:
            issues.append('%s decoded size %s vs %s. Check CDN resize %s'%
                          (key,native,size,obj.get('resize',{})))
    if issues:
        raise ValueError('\n'.join(issues))
    print('Reported geometry matches. Check identity, guest visibility and seams visually.')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('recipe',type=Path)
    p.add_argument('folder',type=Path)
    p.add_argument('--expected',help='Review ID previously shown in chat')
    p.add_argument('--measured',type=Path,help='JSON object returned by measure.js')
    p.add_argument('--index',type=int,help='Which candidates[] item (zero-based)')
    a = p.parse_args()
    geom = check(a.folder/'review.json',a.recipe.resolve(),a.expected)
    if a.measured:
        compare(geom,json.loads(a.measured.read_text(encoding='utf-8-sig')),a.index)


if __name__=='__main__':
    try:
        main()
    except (OSError,ValueError,KeyError,TypeError) as error:
        raise SystemExit('verify: '+str(error))
