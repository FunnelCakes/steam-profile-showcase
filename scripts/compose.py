"""Aspect-safe layered artwork and screen-coordinate background sampling."""
from pathlib import Path
from math import sin, cos, tau
from bisect import bisect_right
import numpy as np
from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFilter, ImageFont, ImageOps


def still(path):
    with Image.open(path) as im:
        if getattr(im, 'is_animated', False):
            raise ValueError('Use a still for layers, or precomposed for a finished looping GIF')
        return ImageOps.exif_transpose(im).convert('RGBA')


def rect(values, size):
    l, t, r, b = values
    if not (0 <= l < r <= 1 and 0 <= t < b <= 1):
        raise ValueError('Expected normalized [left, top, right, bottom]')
    w, h = size
    box = round(l*w), round(t*h), round(r*w), round(b*h)
    if box[2] == box[0] or box[3] == box[1]:
        raise ValueError('Empty rectangle after rounding')
    return box


def bounded(num):
    if not 0 <= num <= 1:
        raise ValueError('Expected fraction 0..1')
    return num


class Backdrop:
    """Cache only the visible patch of each frame on disk, not the entire movie in RAM."""
    def __init__(self, path, cfg, canvas, tmp):
        self.files, self.times = [], []
        self.path, self.size = path, canvas
        self.fill = cfg.get('base', '#000000')
        self.video = path.suffix.lower() in ('.webm', '.mp4')
        self.period = 0
        if not self.video:
            frame = still(path)
            self.geometry(cfg, frame.size)
            self.first = self.patch(frame)
            return
        import av
        with av.open(str(path),format=path.suffix.lower()[1:],options={"protocol_whitelist":"file"}) as movie:
            if movie.streams.audio:
                raise ValueError('Use a video-only background with no audio track')
            track = movie.streams.video[0]
            rate = float(track.average_rate or track.guessed_rate or 0)
            for index, frame in enumerate(movie.decode(video=0)):
                if index == 0:
                    self.geometry(cfg, (frame.width,frame.height))
                    start = frame.time or 0
                if frame.time is None and not rate:
                    raise ValueError('Background has no frame timing')
                t = frame.time - start if frame.time is not None else index / rate
                tile = self.patch(frame.to_image())
                if index == 0:
                    self.first = tile
                if cfg.get('precomposed') or cfg.get('mode','static') == 'static':
                    return
                if self.times and t <= self.times[-1]:
                    raise ValueError('Background timestamps out of order')
                self.times.append(t)
                dst = Path(tmp) / ('bg-%06d.rgb' % index)
                dst.write_bytes(tile.tobytes())
                self.files.append(dst)
            if not self.times:
                raise ValueError('Video contains no frames')
            delta = float(np.median(np.diff(self.times))) if len(self.times)>1 else 1/(rate or 1)
            self.period = self.times[-1] + delta
            if track.duration and track.time_base:
                duration = float(track.duration*track.time_base)
                if abs(duration-self.period) < 2*delta:
                    self.period = duration

    def geometry(self, cfg, raw):
        self.raw = raw
        self.screen = tuple(cfg.get('background_size', raw))
        w,h = self.screen
        if min(w,h)<1 or abs(h*raw[0]/raw[1]-w)>1.5:
            raise ValueError('background_size must keep the actual aspect ratio')
        self.origin = tuple(cfg.get('origin', [round(w/2-465),256]))
        x,y = self.origin
        if not all(type(k) is int for k in (x,y,w,h)):
            raise ValueError('Use whole CSS pixels for background_size and origin')
        if x+self.size[0]<=0 or y+self.size[1]<=0 or x>=w or y>=h:
            raise ValueError('Artwork is entirely outside background. Check origin and background_size')

    def patch(self, frame):
        if frame.size != self.screen:
            frame = frame.resize(self.screen, Image.Resampling.LANCZOS)
        tile = Image.new('RGB',self.size,self.fill)
        offset = tuple(-i for i in self.origin)
        tile.paste(frame,offset,frame.getchannel('A') if 'A' in frame.getbands() else None)
        return tile

    def at(self, seconds):
        if not self.files:
            return self.first.copy()
        i = max(0,bisect_right(self.times, seconds % self.period + .00001)-1)
        return Image.frombytes('RGB',self.size,self.files[i].read_bytes())


def feather(im, px, opacity):
    w,h = im.size
    alpha = im.getchannel('A')
    if px < 0 or px > min(w,h)/2:
        raise ValueError('Feather must fit within half of each image dimension')
    if px:
        y,x = np.ogrid[:h,:w]
        d = np.minimum(np.minimum(x,w-1-x), np.minimum(y,h-1-y))
        k = np.clip(d / px, 0, 1)
        fade = Image.fromarray(np.rint(255*k*k*(3-2*k)).astype('uint8'))
        alpha = ImageChops.multiply(alpha,fade)
    im.putalpha(alpha.point(lambda v: round(v*bounded(opacity))))


def layer(item, source, base, size):
    unknown = set(item)-set('image crop box fit anchor mask polygon outside softness feather opacity drift'.split())
    if unknown:
        raise ValueError('Unknown layer keys: '+str(unknown))
    data = still(base/item['image']) if item.get('image') else source.copy()
    if item.get('mask'):
        with Image.open(base/item['mask']) as file:
            mask = ImageOps.exif_transpose(file).convert('L')
        if mask.size != data.size:
            raise ValueError('Mask and oriented, uncropped image must have the same pixel size')
        data.putalpha(ImageChops.multiply(data.getchannel('A'),mask))
    if 'polygon' in item:
        # Mark the subject on the oriented original before any crop or resampling.
        pts = [(round(bounded(x)*(data.width-1)),round(bounded(y)*(data.height-1)))
               for x,y in item['polygon']]
        radius = item.get('softness',0)
        if len(pts)<3 or radius<0:
            raise ValueError('Check the polygon and its blur radius')
        keep = Image.new('L',data.size,round(255*bounded(item.get('outside',0))))
        ImageDraw.Draw(keep).polygon(pts,fill=255)
        keep = keep.filter(ImageFilter.GaussianBlur(radius))
        data.putalpha(ImageChops.multiply(data.getchannel('A'),keep))
    elif 'outside' in item or 'softness' in item:
        raise ValueError('outside and softness require a polygon')
    data = data.crop(rect(item.get('crop',[0,0,1,1]), data.size))
    l,t,r,b = rect(item.get('box',[0,0,1,1]), size)
    ax,ay = map(bounded,item.get('anchor',[.5,.5]))
    fit = item.get('fit','contain')
    if fit == 'cover':
        obj = ImageOps.fit(data,(r-l,b-t),Image.Resampling.LANCZOS,centering=(ax,ay))
    elif fit == 'contain':
        obj = ImageOps.contain(data,(r-l,b-t),Image.Resampling.LANCZOS)
    else:
        raise ValueError('fit must be contain or cover')
    left,top = l+round((r-l-obj.width)*ax),t+round((b-t-obj.height)*ay)
    feather(obj,item.get('feather',min(36,min(obj.size)//8)),item.get('opacity',1))
    dx,dy,cycles,phase = item.get('drift',[0,0,1,0])
    if type(cycles) is not int or cycles<=0:
        raise ValueError('Drift cycles must be a positive integer')
    return obj,left,top,dx,dy,cycles,phase


def lettering(item, base, size):
    # Font path is explicit so that a local fallback never silently changes a title.
    unknown = set(item)-set('box text font index stroke color outline gradient'.split())
    if unknown:
        raise ValueError('Unknown title keys: '+str(unknown))
    l,t,r,b = rect(item['box'],size)
    text = item['text']
    if not text.strip():
        raise ValueError('Empty title')
    aa = 3
    stroke = round(item.get('stroke',0)*aa)
    w,h = (r-l)*aa, (b-t)*aa
    for pts in range(h,0,-max(1,h//90)):
        f = ImageFont.truetype(str(base/item['font']),pts,index=item.get('index',0))
        canvas = Image.new('RGBA',(w,h))
        pen = ImageDraw.Draw(canvas)
        bounds = pen.multiline_textbbox((0,0),text,font=f,stroke_width=stroke,align='center')
        tw, th = bounds[2]-bounds[0],bounds[3]-bounds[1]
        if tw<=w and th<=h:
            pos = ((w-tw)/2-bounds[0],(h-th)/2-bounds[1])
            pen.multiline_text(pos,text,font=f,
                               fill=item.get('color','#fff5df'),stroke_width=stroke,
                               stroke_fill=item.get('outline','#100d17'),align='center')
            if 'gradient' in item:
                tones = np.asarray([ImageColor.getrgb(v)[:3] for v in item['gradient']])
                if len(tones)<2:
                    raise ValueError('Title gradient requires at least two colors')
                mask = Image.new('L',(w,h))
                ImageDraw.Draw(mask).multiline_text(pos,text,font=f,align='center',fill=255)
                stops = np.linspace((h-th)/2,(h+th)/2,len(tones))
                rgb = np.stack([np.interp(np.arange(h),stops,row) for row in tones.T],axis=1)
                gradient = Image.fromarray(rgb.astype('uint8')[:,None,:]).resize((w,h))
                canvas.paste(gradient,(0,0),mask)
            return canvas.resize((r-l,b-t),Image.Resampling.LANCZOS),l,t,0,0,1,0
    raise ValueError('Text does not fit')


class Composition:
    def __init__(self, image, cfg, base, size):
        self.layers = [layer(item,image,base,size) for item in cfg.get('layers',[{}])]
        if not any(obj.getchannel('A').getbbox() for obj,*_ in self.layers):
            raise ValueError('No visible artwork. Check opacity, crop, mask and polygon')
        self.layers.extend(lettering(item,base,size) for item in cfg.get('titles',[]))
        self.lights = []
        for item in cfg.get('lights',[]):
            unknown = set(item)-set('at radius cycles color power phase'.split())
            if unknown:
                raise ValueError('Unknown light keys: '+str(unknown))
            x,y = (round(bounded(i)*s) for i,s in zip(item['at'],size))
            rad = int(item.get('radius',14))
            if rad<1 or rad>max(size):
                raise ValueError('Invalid light radius')
            n = item.get('cycles',1)
            if type(n) is not int or n<=0:
                raise ValueError('Light cycles must be a positive integer')
            l,r = max(0,x-2*rad),min(size[0],x+2*rad+1)
            t,b = max(0,y-2*rad),min(size[1],y+2*rad+1)
            yy,xx = np.ogrid[t:b,l:r]
            k = np.exp(-((xx-x)**2+(yy-y)**2)/rad**2)
            glow = k[...,None]*ImageColor.getrgb(item.get('color','#ffe8be'))[:3]
            self.lights.append(((l,t,r,b),glow*bounded(item.get('power',.45)),n,item.get('phase',0)))

    def at(self, frame, phase):
        for obj,x,y,dx,dy,n,start in self.layers:
            a = tau*(n*phase+start)
            frame.paste(obj,(round(x+dx*sin(a)),round(y+dy*cos(a))),obj.getchannel('A'))
        for box,glow,n,start in self.lights:
            strength = (.5+.5*cos(tau*(n*phase+start)))**3
            rgb = np.asarray(frame.crop(box),dtype='float32')
            frame.paste(Image.fromarray(np.clip(rgb+glow*strength,0,255).astype('uint8')),box)
        return frame
