"""Fallback for small clocks. Anchor on the leading zero, mask overlays."""
from .video import oriented
import cv2 as cv
import numpy as np
from .raid import VARIANTS,IDS,unit
from .geometry import inside

ZERO=np.median(VARIANTS[IDS==0],axis=0).astype('uint8')
BANK=VARIANTS.astype('float32').reshape(-1,117)


def digits(p):
    # A watermark extending below the baseline cannot be part of a digit.
    cells=np.stack([p[:,x:x+9] for x in (0,9,23,32)])
    mask=np.ones((4,13,9),np.float32)
    mask[:,5:,:]*=(cells[:,13:16].mean(1)<155)[:,None,:]
    result=''
    quality=1.
    for i,(cell,m) in enumerate(zip(cells,mask)):
        keep=m.ravel()>0
        if keep.sum()<70:
            return None
        bank=BANK[:,keep]
        values=cell[:13].reshape(-1)[keep]
        if values.std()<10:
            return None
        s=unit(bank)@unit(values)
        allowed=6 if i==2 else 10
        best=sorted((s[IDS==j].max(),j) for j in range(allowed))
        q,j=best[-1]
        if q<.79 or q-best[-2][0]<.018 or (i==0 and j):
            return None
        result+=str(j)
        quality=min(quality,float(q))
    return result[:2]+':'+result[2:],round(quality,3)


class Reader:
    def __init__(self):
        self.glyphs=None
        self.anchor=None
        self.due=-1

    def observe(self,video,mapping,f):
        if not f['visible'] or f['source']!='raid' or not hasattr(video,'raw'):
            return
        frame=video.raw
        if frame.format.name not in ('yuv420p','yuvj420p','nv12','yuv422p','yuv444p'):
            return
        plane=frame.planes[0]
        a=np.frombuffer(plane,np.uint8).reshape(-1,plane.line_size)[:frame.height,:frame.width]
        a=oriented(a,frame)
        box=tuple(map(round,f['regions']['timer']['raw_box']))
        matrix=glyph_matrix(a,box)
        self.glyphs=(f['t'],box,matrix)
        f['clock_candidates']=rank(matrix)
        if f['clock']:
            f['clock_candidates'].append((f['clock'],f['clock_score']))
        l,t,r,b=map(round,mapping.box(mapping.content,'decoded','raw'))
        x,_,u,_=f['regions']['cost']['raw_box']
        scale=(u-x)/240
        def attempt(anchor):
            x,y,k=anchor
            box=(x-round(4*k),y-round(3*k),x+round(78*k),y+round(16*k))
            if not inside(box,a.shape) or y+round(16*k)>b:
                return False
            p=cv.resize(a[y:y+round(16*k),x:x+round(41*k)],(41,16))
            hit=digits(p)
            if not hit or hit[1]<.87:
                return False
            self.anchor=anchor
            f['clock_candidates'].append(hit)
            if f['clock']:
                return True
            f['clock'],f['clock_score']=hit
            f['clock_precision']='seconds'
            rect=list(map(round,mapping.box(box,'raw','canvas')))
            f['boxes']['timer']=rect
            f['regions']['timer'].update(box=rect,raw_box=box,score=hit[1],located=True,
                readable=True,status='confirmed',last_reliable=f['t'],basis='native masked MM:SS',failure=None)
            return True
        if self.anchor and attempt(self.anchor):
            return
        if f['t']<self.due:
            return
        self.due=f['t']+.4
        left=round(l+(r-l)*.62)
        patch=a[t:round(t+(b-t)*.17),left:r]
        options=[]
        for h in range(max(7,round(13*scale)-2),round(13*scale)+3):
            k=h/13
            if h>min(patch.shape):
                continue
            z=cv.resize(ZERO,(round(9*k),h))
            scores=cv.matchTemplate(patch,z,cv.TM_CCOEFF_NORMED)
            for _ in range(4):
                _,q,_,(x,y)=cv.minMaxLoc(scores)
                if q<.76:
                    break
                options.append((q,x+left,y+t,k))
                scores[max(y-3,0):y+4,max(x-4,0):x+5]=-1
        for _,x,y,k in sorted(options,reverse=True):
            for dx in (0,-1,1):
                if attempt((x+dx,y,k)):
                    return


def glyph_matrix(gray,box):
    """Test small baseline/pitch offsets on the source luminance plane."""
    x,y,r,b=map(round,box)
    if not inside((x,y,r,b),gray.shape) or not 3.2<(r-x)/max(b-y,1)<5.5:
        return None
    p=cv.resize(gray[y:b,x:r],(82,19))
    if p.std()<12:
        return None
    offsets=(4,13,26,35,49,59,68)
    patches=np.stack([p[dy:dy+13,x+dx:x+dx+9] for dy in (2,3,4)
                      for x in offsets for dx in (-2,-1,0,1,2)])
    sims=unit(patches.reshape(-1,117))@UNIT.T
    # Same baseline for all digits. A glyph can shift slightly horizontally.
    scores=np.stack([sims[:,IDS==i].max(1) for i in range(10)],1).reshape(3,7,5,10)
    return scores.max(2)


def alternatives(gray,box):
    return rank(glyph_matrix(gray,box))


def rank(scores):
    if scores is None:
        return []
    result=[]
    for line in scores:
        digits=''.join(map(str,line.argmax(1)))
        if digits[0]!='0' or int(digits[2])>5:
            continue
        for n in (7,4):
            top=np.sort(line[:n],axis=1)
            q=float(top[:,-1].min())
            if q>=.81 and min(top[:,-1]-top[:,-2])>=.025:
                result.append((digits[:2]+':'+digits[2:4]+('.'+digits[4:] if n==7 else ''),round(q,3)))
                break
    return sorted(set(result),key=lambda pair:('.' in pair[0],pair[1]),reverse=True)


UNIT=unit(BANK)
