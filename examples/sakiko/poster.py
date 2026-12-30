"""Reproduce the supplied original's approved crop and typesetting. No general defaults."""
import argparse
import hashlib
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageChops


def design(src, fonts):
    S=3
    W,H=630,900
    X=np.arange(W*S,dtype='f')[None,:]/S
    Y=np.arange(H*S,dtype='f')[:,None]/S
    def ramp(t):
        t=np.clip(t,0,1)
        return t*t*(3-2*t)
    def merge(box,xy,scale,alpha,light=1,flip=False):
        im=src.crop(box)
        if flip:im=im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        w,h=[round(v*scale*S) for v in im.size];x,y=[round(v*S) for v in xy]
        ix,iy=max(0,x),max(0,y);ex,ey=min(W*S,x+w),min(H*S,y+h)
        piece=im.resize((w,h),Image.Resampling.LANCZOS).crop((ix-x,iy-y,ex-x,ey-y))
        m=np.broadcast_to(alpha,(S*H,S*W))[iy:ey,ix:ex,None]
        b=a[iy:ey,ix:ex]
        b+=(np.asarray(piece)*light-b)*m
    a=np.zeros((S*H,S*W,3),'f')+[15,9,19]
    a+=np.exp(-((X-315)/200)**2-((Y-60)/95)**2)[:,:,None]*[39,7,16]
    merge((390,0,1220,941),(-21,123),.79,ramp((866-Y)/10)*ramp((Y-123)/(8+67*ramp((np.abs(X-344)-66)/75))))
    merge((0,0,390,310),(0,0),.58,ramp((210-X)/90)*ramp((163-Y)/55),.91)
    merge((0,0,390,310),(404,0),.58,ramp((X-420)/90)*ramp((163-Y)/55),.91,True)
    merge((466,183,651,300),(-13,206),.94,ramp((79-np.hypot(X-12,Y-256))/21)*ramp((315-Y)/19))
    merge((320,45,530,270),(0,118),.72,ramp((78-np.hypot(X-85,Y-208))/32),1.04)
    merge((0,457,470,941),(0,634),.55,ramp((176-X+0.55*np.maximum(0,Y-809))/45)*ramp((Y-640)/119))
    merge((1260,490,1672,941),(415.76,665.5),.52,ramp((X-505)/43)*ramp((Y-666)/88))
    def getfont(font,sz,s=S):return ImageFont.truetype(str(fonts/font),round(sz*s))
    def tracked(d,x,y,t,font,size,space,col):
        f=getfont(font,size)
        widths=[f.getlength(c) for c in t]
        x=x*S-(sum(widths)+(len(t)-1)*space*S)/2
        for c,w in zip(t,widths):
            d.text((x+w/2,y*S),c,font=f,anchor='mm',fill=col)
            x+=w+space*S
    out=Image.fromarray(np.clip(a,0,255).astype('uint8'))
    d=ImageDraw.Draw(out)
    def line(x,y,u,v,col,w=.65):d.line((x*S,y*S,u*S,v*S),fill=col,width=round(w*S))
    def gem(x,y,r,c):
        d.polygon([(x*S,(y-r)*S),((x+r*.48)*S,y*S),(x*S,(y+r)*S),((x-r*.48)*S,y*S)],fill=c)
    rose='#da96a3'
    pearl='#ffe7da'
    for z in [-1,1]:
        def L(x,y,u,v,c=rose,w=.6):line(315+x*z,y,315+u*z,v,c,w)
        L(9,22,76,22,'#a66679')
        L(186,59,229,59,'#db9fa6')
        L(178,63,219,63,'#9e5a6d')
        gem(315+z*232,59,5,rose)
        gem(315+z*83,22,2.5,rose)
    gem(315,22,7,pearl);line(307,22,323,22,pearl)
    mask=Image.new('L',out.size)
    md=ImageDraw.Draw(mask)
    for c,x,y,size in zip('黒のバースデイ',[172,220,266,315,364,415,463],[57,65,59,60,60,57,60],[64,34,52,47,50,55,49]):
        tracked(md,x,y,c,'yumindb.ttf',size,0,255)
    def grow(q,n):return q.filter(ImageFilter.MaxFilter(2*n+1))
    def paint(m,col):
        out.paste(col,(0,0,*out.size),m)
    edge=grow(mask,5)
    paint(ImageChops.offset(edge,2,6).filter(ImageFilter.GaussianBlur(5)),'#030108')
    paint(edge,'#300712')
    paint(grow(mask,4),'#ba8290')
    paint(grow(mask,3),'#420c1d')
    paint(grow(mask,1),'#720e2f')
    def metal():
        shades=np.array([[255,225,192],[255,253,234],[209,163,171],[255,241,222],[233,186,174],[149,71,87]])
        stops=[25,44,58,60,74,91]
        tone=np.stack([np.interp(Y+X*.006,stops,q) for q in shades.T],axis=2)
        noise=np.random.default_rng(15).normal(0,12,(H*S,W*S,1))
        return Image.fromarray(np.clip(tone+noise,0,255).astype('uint8'))
    paint(mask,metal())
    paint(ImageChops.subtract(mask,ImageChops.offset(mask,1,2)),'#fff5dd')
    for z in [-1,1]:
        cx=315+z*186
        for j in [-1,1]:
            for width,height in [(30,14),(21,20)]:
                pts=[(S*(cx+z*(width*t)),S*(59+j*height*np.sin(np.pi*t)*(1-t*.45))) for t in np.linspace(0,1,65)]
                d.line(pts,fill='#bd8292',width=2)
        gem(cx,59,23,'#b5868e');gem(cx,59,19,'#480b21');gem(cx,59,11,'#dfafab');gem(cx,59,8,'#961236')
        gem(cx,56,2,pearl)
    tracked(d,315,106,'BLACK BIRTHDAY','GARA.TTF',14,4.3,rose)
    tracked(d,315,873,'SAKIKO TOGAWA','GARA.TTF',13,3.8,pearl)
    for z in [-1,1]:
        gem(315+z*105,873,4,rose)
        line(315+z*112,873,315+z*157,873,'#a66679')
    art=out.resize((630,900),Image.Resampling.LANCZOS)
    return art


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--original',type=Path,required=True)
    p.add_argument('--fonts',type=Path,required=True,help='Directory with licensed yumindb.ttf and GARA.TTF')
    p.add_argument('--out',type=Path,required=True)
    args = p.parse_args()
    if hashlib.sha256(args.original.read_bytes()).hexdigest()!='f669820d12ed740418ce12264215e81d66cc816587b584c8ba9aef0a28dd3a6a':
        raise ValueError('Wrong source for this specific design. For new images use scripts/render.py')
    art = design(Image.open(args.original).convert('RGB'),args.fonts)
    args.out.parent.mkdir(exist_ok=True,parents=True)
    with args.out.open('xb') as dest:
        art.save(dest,format='PNG')
    print('Poster SHA-256:',hashlib.sha256(args.out.read_bytes()).hexdigest())
