"""Create a fresh, local-only review package. This tool has no publishing or approval path."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import numpy as np
from PIL import Image, ImageColor
from compose import Backdrop, Composition, bounded, still

ALLOWED = set(('name image background background_name background_size origin base layout width '
               'main gap right height mode precomposed layers titles lights seconds fps threshold '
               'regions max_bytes panel_opacity blur availability theme').split())


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda: f.read(1024*512),b''):
            h.update(b)
    return h.hexdigest()


def facts(path, expected_size, animated, limit):
    if path.stat().st_size > limit:
        raise ValueError('File exceeds max_bytes: '+path.name)
    with Image.open(path) as im:
        if im.size != expected_size or im.format != ('GIF' if animated else 'PNG'):
            raise ValueError('Unexpected dimensions or format in '+path.name)
        if im.getexif().get(274,1)!=1:
            raise ValueError('Normalize EXIF orientation before using precomposed art')
        frames = im.n_frames
        if animated and (frames<2 or im.info.get('loop')!=0):
            raise ValueError('Expected an infinitely looping GIF')
        if not animated and frames != 1:
            raise ValueError('Animated PNG is not a static image')
        ms = []
        for i in range(frames):
            im.seek(i)
            im.load()
            if animated:
                ms.append(im.info.get('duration',0))
                if ms[-1]<20:
                    raise ValueError('Missing frame delay or delay below 20ms')
    return dict(file=path.name,size=expected_size,bytes=path.stat().st_size,frames=frames,
                duration_ms=sum(ms),delays_ms=ms,sha256=sha(path))


def uri(path):
    types = {'.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg',
             '.gif':'image/gif','.webp':'image/webp','.mp4':'video/mp4','.webm':'video/webm'}
    if path.suffix.lower() not in types:
        raise ValueError('Unsupported preview format: '+path.suffix)
    return 'data:'+types[path.suffix.lower()]+';base64,'+base64.b64encode(path.read_bytes()).decode('ascii')


def write_preview(out, cfg, bg, manifest):
    payload = dict(manifest['geometry'])
    payload.update(name=cfg.get('name','作品预览'),bgname=cfg.get('background_name',bg.path.stem),
                   status=cfg.get('availability','使用条件待核实'),theme=cfg.get('theme','面板示意'),
                   opacity=bounded(cfg.get('panel_opacity',.55)), blur=int(cfg.get('blur',0)),
                   fill='#%02x%02x%02x'%ImageColor.getrgb(bg.fill)[:3],
                   bg=uri(bg.path), video=bg.video, animated=manifest['mode']=='animated',
                   art=[uri(out/f['file']) for f in manifest['files']],
                   bytes=[f['bytes'] for f in manifest['files']])
    template = (Path(__file__).resolve().parents[1]/'assets'/'preview.html').read_text(encoding='utf-8')
    data = json.dumps(payload,ensure_ascii=True,allow_nan=False).replace('<',r'\u003c')
    (out/'preview.html').write_text(template.replace('__PAYLOAD__',data),encoding='utf-8')


def draw(cfg, composition, bg, cuts, out, tmp, animated, limit):
    size = bg.size
    if not animated:
        img = composition.at(bg.at(0),0)
        for name,x,w in cuts:
            img.crop((x,0,x+w,size[1])).save(out/(name+'.png'), optimize=True)
        return {}
    from gifpack import encode_gif
    seconds = float(cfg.get('seconds',bg.period or 4))
    fps = float(cfg.get('fps',min(50,len(bg.times)/bg.period) if bg.period else 25))
    count = round(seconds*fps)
    if count<2 or not 0<fps<=50 or count/seconds>50.00001:
        raise ValueError('Choose a duration of at least two frames and a rate up to 50 fps')
    if bg.period and abs(seconds-round(seconds/bg.period)*bg.period)>.01:
        raise ValueError('Choose whole background cycles. One cycle = %.6fs'%bg.period)
    frames = np.memmap(str(Path(tmp)/'frames.rgb'),mode='w+',dtype='uint8',
                       shape=(count,size[1],size[0],3))
    result = {}
    try:
        for i in range(count):
            q = i/count
            frames[i] = composition.at(bg.at(q*seconds),q)
        for name,x,w in cuts:
            stats = encode_gif(frames[:,:,x:x+w,:], out/(name+'.gif'), min(50,count/seconds), limit,
                               regions=cfg.get('regions',{}).get(name),
                               threshold=cfg.get('threshold',14))
            result[name] = stats
        if all(info['seam']['static_output'] for info in result.values()):
            raise ValueError('No visible motion survived. Use static mode or adjust the effects')
    finally:
        frames._mmap.close()
    return result


def provenance(cfg, base, recipe):
    inputs = [recipe, base/cfg['image'], base/cfg['background']]
    for item in cfg.get('layers',[]):
        inputs.extend(base/item[k] for k in ('image','mask') if k in item)
    inputs.extend(base/item['font'] for item in cfg.get('titles',[]))
    return [dict(name=i.name,sha256=sha(i)) for i in inputs]


def build(recipe, out):
    recipe,out = Path(recipe).resolve(strict=True),Path(out).resolve()
    cfg = json.loads(recipe.read_text(encoding='utf-8-sig'))
    if set(cfg)-ALLOWED:
        raise ValueError('Unknown settings: '+str(set(cfg)-ALLOWED))
    base = recipe.parent
    art = base/cfg['image']
    ready = cfg.get('precomposed',False)
    mode = cfg.get('mode','static')
    layout = cfg.get('layout','featured')
    if mode not in ('static','animated') or layout not in ('featured','split'):
        raise ValueError('Check mode and layout')
    animated = mode=='animated'
    if ready and (layout!='featured' or set(cfg)&set('layers titles lights regions fps threshold seconds'.split())):
        raise ValueError('precomposed preserves one finished file without any edits')
    if not animated and set(cfg)&set('regions fps threshold seconds'.split()):
        raise ValueError('Timing/encoder settings require animated mode')
    if layout=='featured':
        if set(cfg)&{'main','gap','right'}:
            raise ValueError('Split dimensions only apply to split layout')
        width = cfg.get('width',630)
        gap = 0
        cuts = [('main',0,width)]
    else:
        if 'width' in cfg:
            raise ValueError('For split use main, gap and right')
        main,gap,right = cfg.get('main',506),cfg.get('gap',9),cfg.get('right',100)
        width = main+gap+right
        cuts = [('main',0,main),('right',main+gap,right)]
    if set(cfg.get('regions',{}))-{k for k,x,w in cuts}:
        raise ValueError('Unknown regions file key')
    if ready:
        with Image.open(art) as im:
            default_h = im.height
    else:
        source = still(art)
        default_h = round(width*source.height/source.width)
    height = cfg.get('height',default_h)
    limit = cfg.get('max_bytes',5000000)
    if any(type(i) is not int or i<1 for i in [height,limit,gap+1]+[w for _,_,w in cuts]):
        raise ValueError('Check dimensions and byte limit')
    size = width,height
    inputs = provenance(cfg,base,recipe)
    if out.exists():
        raise FileExistsError('Choose a new review folder, e.g. v02')
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=str(out.parent),prefix='.render-') as tmp:
        stage = Path(tmp)/'review'
        stage.mkdir()
        bg = Backdrop(base/cfg['background'],cfg,size,tmp)
        ext = '.gif' if animated else '.png'
        if ready:
            shutil.copyfile(art,stage/('main'+ext))
            stats = {}
        else:
            layers = Composition(source,cfg,base,size)
            stats = draw(cfg,layers,bg,cuts,stage,tmp,animated,limit)
        files = [facts(stage/(name+ext),(w,height),animated,limit) for name,x,w in cuts]
        if len(files)==2 and files[0]['delays_ms']!=files[1]['delays_ms']:
            raise ValueError('Split file timing mismatch')
        warnings = ['Local simulation. Placement, permissions, actual sizing and visible seams require review.']
        if bg.video:
            warnings.append('Independent playback. Check the edges with a time offset.')
            if not animated:
                warnings.append('Static artwork captures only the first video frame.')
        if bg.origin[1]+height>bg.screen[1]:
            warnings.append('Artwork extends below background. Inspect the transition into the page base.')
        if height>630 and layout=='featured':
            warnings.append('Compare the 630px height simulation before choosing a layout.')
        for key,info in stats.items():
            if info['seam']['inspect_wrap'] or info['seam']['static_output']:
                warnings.append('Review '+key+' loop boundary / motion')
        geom = dict(layout=layout,width=width,height=height,gap=gap,
                    cuts=cuts,origin=bg.origin,background_size=bg.screen)
        report = dict(schema=1,state='preview_only',mode=mode,geometry=geom,inputs=inputs,
                      files=files,encoding=stats,warnings=warnings)
        write_preview(stage,cfg,bg,report)
        report['preview_sha256'] = sha(stage/'preview.html')
        if inputs != provenance(cfg,base,recipe):
            raise ValueError('An input changed during rendering')
        (stage/'review.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        stage.rename(out)
    print('LOCAL PREVIEW ONLY', out/'preview.html')
    print('Review ID:',sha(out/'review.json')[:12])
    for f in files:
        print(f['file'],f['size'],f['bytes'],'bytes',f['frames'],'frames')
    for warning in warnings:
        print(warning)
    return report


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('recipe',type=Path)
    parser.add_argument('--out',type=Path,required=True)
    args = parser.parse_args()
    build(args.recipe,args.out)
