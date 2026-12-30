"""Rebuild just the original approved composition. Use scripts/render.py for new art."""
from pathlib import Path
from math import sin, cos, pi, tau
import argparse
import hashlib
import json
import sys
import tempfile

import av
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageEnhance

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))


def original_renderer(src, poster, spark_bg):
    W,H=630,944
    N=150
    Y,X=np.mgrid[:H,:W].astype('f')
    def ramp(t):
        t=np.clip(t,0,1);return t*t*(3-2*t)
    def toIm(t):return Image.fromarray(np.clip(t+.5,0,255).astype('uint8'))
    def mat(poly,r=1,wh=(W,H),expand=0):
        q=Image.new('L',wh);ImageDraw.Draw(q).polygon(poly,fill=255)
        if expand:q=q.filter(ImageFilter.MaxFilter(expand*2+1))
        return np.asarray(q.filter(ImageFilter.GaussianBlur(r)),dtype='f')/255
    def alpha(top,bg,m):return bg+(top-bg)*m[...,None]
    def arr(im):return np.asarray(im,dtype='f')
    def scene():
        B=np.zeros((H,W,3),'f')
        B[:824]=spark_bg.mean(axis=0,dtype='f')
        lay=Image.new('RGB',(W,H),'#0d0712')
        lay.paste(poster,(0,22))
        A=arr(lay)
        # protect the silhouette, transition to the actual profile background at the perimeter
        P=mat([(254,193),(290,156),(411,150),(481,234),(482,263),(421,281),(469,319),(490,368),(445,386),(562,479),(544,563),(502,608),(466,610),(454,613),(459,723),(471,806),(510,852),(501,884),(429,883),(375,746),(377,673),(318,717),(247,815),(268,878),(208,876),(154,844),(205,743),(240,707),(141,684),(49,621),(41,596),(93,530),(116,485),(206,451),(124,425),(75,357),(94,321),(167,269),(204,253),(209,204)],10,expand=6)
        edge=ramp((np.minimum(X,W-1-X)-2)/63)*ramp((np.minimum(Y,H-1-Y)-21)/60)
        title=ramp((163-Y)/62)*ramp((Y-22)/38)*ramp((np.minimum(X,W-1-X)-17)/80)
        bottom=ramp((Y-816)/62)*ramp((922-Y)/19)*ramp((np.minimum(X,W-1-X)-2)/22)
        m=np.maximum(np.maximum(.87*title,.94*bottom),edge*.38)
        m=np.maximum(m,P*edge*(1-.82*ramp((310-X)/130)*ramp((401-Y)/135)*ramp((Y-124)/75)))
        m=np.maximum(m,ramp((np.max(A,axis=-1)-80)/60)*ramp((Y-22)/18)*ramp((922-Y)/17)*ramp((np.minimum(X,W-1-X)-4)/25))
        frame=alpha(A,B,m)+(1-m[...,None])*np.maximum(A-[17,11,20],0)*(1-B/255)*ramp((Y-22)/18)[...,None]*ramp((922-Y)/23)[...,None]*ramp((np.minimum(X,W-1-X)-2)/40)[...,None]
        frame=alpha(frame,B,ramp((Y-22)/20)*ramp((922-Y)/18))
        # pass the unoccluded fraction of each pixel through to the moving outer scene
        rim=ramp((Y-22)/20)*ramp((922-Y)/18)
        shine=np.maximum(A-np.float32([17,11,20]),0)*ramp((Y-22)/18)[...,None]*ramp((922-Y)/23)[...,None]*ramp((np.minimum(X,W-1-X)-2)/40)[...,None]
        trans=1-rim[:,:,None]+rim[:,:,None]*(1-m[...,None])*(1-shine/255)
        return frame.astype('f'),B,trans.astype('f')
    from scipy.ndimage import map_coordinates
    def sample(pix,ry,rx):
        return np.stack([map_coordinates(pix[:,:,i],(ry,rx),order=1,mode="nearest") for i in range(3)],axis=-1)
    def gate(a,b,c,d,x):return ramp((x-a)/(b-a))*ramp((d-x)/(d-c))
    def bell(x):return np.exp(-x*x)
    def build_motion(base):
        # motion zones are bound to the observed seams of the original hair, bodice and skirt
        maps=[]
        def add(left,top,width,height,fn):
            crop=(slice(top,top+height),slice(left,left+width))
            x=X[crop];y=Y[crop]
            maps.append((crop,x-left,y-top,fn(x,y)))
        def locks(x,y):
            # left ponytail falls in three lengths: root, outer curl and lower spiral.
            sx=gate(73,90,317,329,x);sy=gate(211,245,463,481,y)
            outer=gate(78,101,223,265,x)*gate(302,345,443,467,y)
            tail=ramp((y-231)/183)*ramp((298-x)/99)
            arm=gate(158,192,243,261,x)*gate(197,224,271,301,y)
            v=gate(230,278,442,462,y)*ramp((306-x)/22)
            wt=sx*sy
            # sequential lag travels along the length of each lock
            f=wt*tail
            shear=bell((y-417+.14*(x-145))/31)
            def phase(t):
                a=t-1.4*tail+.38*shear
                dx=f*(6.2*np.sin(a)+2.7*np.sin(2*a+.41))+arm*(1.55*sin(2*t+.1))
                dy=f*(6.3*np.cos(a-.3)+2.4*np.sin(2*a-.25))+outer*2.4*np.cos(2*a)
                dy+=wt*shear*1.9*np.sin(a-1)
                dx+=v*ramp((x-220)/55)*wt*(1.35*sin(t+.3)+.8*sin(2*t))
                return dx,dy
            return phase
        def wisps(x,y):
            k=gate(397,436,474,487,x)*gate(338,368,401,420,y)
            q=(x-427)*.021
            return lambda t:(k*2.6*np.sin(2*t-q),k*(3.1*np.cos(2*t-q)+2*np.cos(t)))
        def skirt(x,y):
            k=gate(38,57,170,271,x)*gate(511,565,678,717,y)
            b=gate(44,75,128,210,x)*gate(502,536,606,647,y)
            p=(x-158)*.012+.7
            return lambda t:(k*(2.1*np.sin(t-p)+1.3*np.sin(2*t-p)),k*(3.3*np.cos(t-p)+1.2*np.cos(2*t-p))+.9*b*sin(2*t))
        def breath(x,y):
            w=gate(285,310,388,427,x)*gate(257,297,330,389,y)
            return lambda t: (-.45*w*sin(2*t),-1.25*w*sin(2*t))
        add(73,197,256,285,locks);add(397,338,91,83,wisps);add(38,502,234,216,skirt);add(285,257,143,133,breath)
        def paint(t):
            f=base.copy()
            for cr,x,y,fn in maps:
                dx,dy=fn(t)
                p=base[cr]
                a=sample(p,y-dy,x-dx)
                m=(abs(dx)+abs(dy))>0.002
                f[cr]=np.where(m[...,None],a,f[cr])
            return f
        return paint

    # rotate loose petals in depth using the original artwork's petals
    def petalsprites():
        result=[]
        for rect in [(435,745,507,798),(1178,790,1246,843),(551,104,602,148),(1343,591,1398,640)]:
            f=arr(src.crop(rect));r,g,b=f.transpose(2,0,1)
            mask=ramp((r-b-2)/38)*ramp((r-38)/43)
            obj=toIm(f*np.array([1.26,1.32,1.20])+[10,4,5])
            obj.putalpha(toIm(255*mask))
            result.append(obj.crop(obj.getbbox()))
        return result
    sprites=petalsprites()
    def add_petals(im,phase):
        # sinusoids represent lateral air currents and the flip between a petal's faces
        for k,(ax,st,w,ampl,period,spin) in enumerate([(80,.09,31,39,2,2),(564,.31,26,35,2,3),(153,.66,18,49,3,2),(500,.52,12,44,3,2),(289,.83,15,64,2,3),(576,.93,35,28,3,2),(203,.26,23,46,2,2),(418,.77,18,50,2,2),(56,.47,16,24,3,2),(482,.06,22,30,2,3),(345,.45,10,55,3,3),(102,.81,13,42,2,4)]):
            v=(phase+st)%1
            ang=tau*(period*v+k*.31)
            cx=ax+ampl*(sin(ang)+.23*cos(2*ang-.44))
            cy=50+837*v+10*sin(ang+.77)
            fade=min(max(0,(cy-54)/80),max(0,(895-cy)/66),1.)
            fade*=1-.80*float(gate(117,150,307,349,cy)*gate(209,248,443,484,cx))
            fade*=1-.56*float(gate(76,110,456,474,cx)*ramp((168-cy)/50))
            pitch=cos(tau*spin*v-1.1*k+.43*sin(ang))
            width=max(3,round(w*(.91+.16*cos(ang))))
            height=max(2,round(w*.75*(.16+.84*abs(pitch))))
            q=sprites[k%len(sprites)].resize((width*2,height*2),Image.Resampling.LANCZOS)
            if pitch<0:q=q.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
            q=q.rotate(ang*25+42*sin(ang)+k*33,resample=Image.Resampling.BICUBIC,expand=True)
            q=q.resize((q.width//2,q.height//2),Image.Resampling.LANCZOS)
            q=ImageEnhance.Brightness(q).enhance(.83+.17*pitch+.16*abs(pitch))
            if width>29:q=q.filter(ImageFilter.GaussianBlur(.57))
            im.paste(q,(round(cx-q.width/2),round(cy-q.height/2)),q.getchannel('A').point(lambda v:round(v*fade*.96)))
    def shine(f,cx,cy,rad,power,col=(255,146,144),spark=False):
        if power<.012:return
        span=int(rad*2)+1
        sl=np.s_[max(0,int(cy-span)):min(H,int(cy+span+1)),max(0,int(cx-span)):min(W,int(cx+span+1))]
        x=X[sl]-cx;y=Y[sl]-cy
        w=bell(x/rad)*bell(y/rad)
        if spark:
            w=w*.16+.94*bell(x/1.15)*bell(y/(rad*.6))+.87*bell(y/1.05)*bell(x/(rad*.48))+bell(x/2)*bell(y/2)
        f[sl]+=w[...,None]*np.array(col)*power
    def luminous(f,t):
        # The same stars and gold seams catch the light in sequence
        for i,(x,y) in enumerate([(177,211),(156,242),(44,357),(528,673),(371,813),(53,755),(584,139),(552,611),(118,715),(142,246),(84,384),(538,729),(268,747),(208,167),(38,496),(579,490),(96,815)]):
            u=(.5+.5*cos((2+i%3)*t-i*2.4))**9
            shine(f,x,y,6+i%6,.7*u,(255,186,208),True)
        for k in [-1,1]:
            shine(f,315+k*186,81,15,.65*(.5+.5*cos(2*t+k*1.4))**4,spark=True)
        shine(f,315,44,12,.8*(.5+.5*cos(2*t-.6))**4,spark=True)
        shine(f,100,229,30,.21*(.5+.5*cos(t-.3)),(201,192,255))
        shine(f,100,229,18,.78*(.5+.5*cos(t-.3))**6,(245,227,255),True)
        # An orbital glint follows the original compass engraving
        x0,y0=567.5,338.5
        shine(f,x0,y0,32,.28*(.75+.45*cos(3*t+.42)))
        shine(f,x0,y0,15,.65*(.5+.5*sin(3*t))**3,spark=True)
        for offset in [0,pi]:
            for j in range(10):
                a=t+offset-j*.055
                shine(f,x0+81*cos(a),y0+81*sin(a),10 if j else 13,.85 if not j else .16*(1-j/10),spark=(j==0))
        for j in range(5):
            a=pi/2+.31*j
            shine(f,x0+110*cos(a),y0-110*sin(a),9,.56*(.5+.5*cos(2*t-j*.8))**5)
        # highlight travels across lettering once per cycle
        u=(t/tau+.92)%1
        if u<.48:
            sl=np.s_[49:108,137:487];x=X[sl];y=Y[sl]
            power=bell((x+.52*(y-80)-(75+1010*u))/22)*ramp((f[sl][:,:,0]-55)/115)
            f[sl]+=power[:,:,None]*np.array([69,64,54])

    def eyes(f,phase):
        # Separate upper lid and iris samples are clipped to the original mask opening.
        t=phase*6
        z=max([max(0,min(1,(t-c+.109)/.096,(c+.150-t)/.137)) for c in (1.48,4.88)])
        z=z*z*(3-2*z)
        for l,r,a,b,glx,gly in [(308,338,[220.5,216.9,217.3,219.6,222.9,227],[222,228,230.4,231.4,232.4,232.7],320.3,223.5),(355,375,[237.4,233.8,232.6,232.5,234.1,237],[239,242.5,244.6,246,244.4,238],362,235)]:
            if z>0:
                sl=np.s_[209:250,l:r];xx=X[sl];yy=Y[sl]
                u=(xx-l)/(r-l-1)
                top=np.interp(u,np.linspace(0,1,6),a)
                low=np.interp(u,np.linspace(0,1,6),b)
                gap=low-top
                curve=top+z*gap*.94
                # sample only existing eyelid colors, wrap upper edge around eye
                v=yy-curve
                sourceY=np.where(v< -1,np.maximum(top-3.1,top-1+(v+1)*.42),top+v)
                lid=sample(f[sl].copy(),sourceY-209,xx-l)
                # reuse pink highlight and skin texture from the right eyelid and cheek
                hskin=sample(f,252+1.9*np.sin(xx*.48)+np.clip(yy-top,0,8)*.43,340+np.sin(xx*.34)*5)
                light=np.clip(.73-.12*np.sin(u*3)+.19*ramp((yy-top)/7),.53,.92)
                hskin=hskin*light[...,None]*np.array([1.14,.87,.93])
                lash=bell(v/1.15)*.90
                lid=alpha(hskin,lid,ramp((1.6-v)/2.2))
                lid=alpha(np.array([29.,11.,31.]),lid,lash)
                opacity=ramp((yy-top+2.4)/2.4)*ramp((curve+2-yy)/1.35)*ramp(u*11)*ramp((1-u)*12)*min(1,z*3.5)
                f[sl]=alpha(lid,f[sl],opacity)
            shine(f,glx,gly,1.24,(1-z)*(.37+.15*cos(tau*phase*2)),(232,194,147))
    def render():
        base,bg,trans=scene()
        move=build_motion(base)
        def animate(q):
            q=q%1
            f=move(tau*q)
            idx=round(q*150)%75
            f[:824]+=(spark_bg[idx]-bg[:824])*trans[:824]
            eyes(f,q)
            luminous(f,tau*q)
            pic=toIm(f)
            add_petals(pic,q)
            return pic
        return animate


    return render()


def replay(args):
    from gifpack import encode_gif
    from render import build
    paths = [p.resolve(strict=True) for p in (args.original, args.poster, args.video)]
    expected = ['f669820d12ed740418ce12264215e81d66cc816587b584c8ba9aef0a28dd3a6a',
                '34327748f2821415408f4ebff98ecd74299621be52f21d321b35bde2d35b16c1',
                'e19fa6fe64f4b631b9c8a76e20ade78c16606a6d4da56c18fcdbeeee71d992f0']
    for path, digest in zip(paths, expected):
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError('This preset requires the original files. For other artwork use render.py. Check ' + path.name)
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    with av.open(str(paths[2])) as video:
        bg = np.stack([frame.to_ndarray(format='rgb24')[256:1080, 495:1125].copy()
                       for frame in video.decode(video=0)])
    if bg.shape != (75, 824, 630, 3):
        raise ValueError('Unexpected background geometry or loop')
    animate = original_renderer(Image.open(paths[0]).convert('RGB'),
                                Image.open(paths[1]).convert('RGB'), bg)
    with tempfile.TemporaryDirectory(dir=str(out)) as tmp:
        buf = np.memmap(str(Path(tmp)/'rgb'), dtype='uint8', mode='w+', shape=(150,944,630,3))
        try:
            for i in range(150):
                buf[i] = animate(i/150)
            stats = encode_gif(buf, out/'replay.gif', 25, args.max_bytes,
                               regions=[[306,209,71,41,5],[86,286,208,182,12],
                                        [0,817,630,69,9],[90,0,449,140,17]])
        finally:
            buf._mmap.close()
    recipe = dict(image='replay.gif', precomposed=True, mode='animated', background=str(paths[2]),
                  name='黒のバースデイ', background_name='Red Sparks', origin=[495,256],
                  panel_opacity=0.30, blur=20, max_bytes=args.max_bytes)
    (out/'encoding.json').write_text(json.dumps(stats, indent=2), encoding='utf-8')
    cfg = out/'recipe.json'
    cfg.write_text(json.dumps(recipe, ensure_ascii=False, indent=2), encoding='utf-8')
    build(cfg, out/'review')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for key in ('original','poster','video','out'):
        p.add_argument('--'+key, type=Path, required=True)
    p.add_argument('--max-bytes', type=int, default=5000000)
    replay(p.parse_args())
