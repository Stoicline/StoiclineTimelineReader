"""Secondary visual clock hypotheses. Never modify detector or battle inputs."""
from .video import oriented
from collections import deque,Counter
import numpy as np
import cv2 as cv
from .native_clock import glyph_matrix, ZERO


def read_candidate(scores):
    if scores is None:
        return
    # Choose one baseline for all seven digits. A weak glyph is only useful
    # if its alternatives separate and the whole line fits exceptionally well.
    line=scores[scores.max(2).mean(1).argmax()]
    values=np.sort(line,axis=1)
    best=values[:,-1]
    margin=best-values[:,-2]
    if min(best)<.64 or best.mean()<.82 or best[0]<.88 or min(margin[:4])<.012:
        return
    s=''.join(map(str,line.argmax(1)))
    if not s.startswith('0') or int(s[1])>4 or int(s[2])>5:
        return
    return s[:2]+':'+s[2:4]+'.'+s[4:],round(float(best.mean()),3)


class Support:
    def __init__(self):
        self.history=deque(maxlen=40)
        self.aligned=None

    def sample(self,gray,f,cache=None):
        if not f['visible'] or f['source']!='raid' or f['scene']['pause']:
            return
        t=f['t']
        while self.history and t-self.history[0][0]>4:
            self.history.popleft()
        box=tuple(round(v) for v in f['regions']['timer']['raw_box'])
        if f['regions']['timer']['located'] and 3.6<(box[2]-box[0])/max(1,box[3]-box[1])<5.1:
            self.history.append((t,box))
        if any('.' in v and v.startswith('0') and v[1] in '01234' for v,q in f.get('clock_candidates',[])):
            return
        if len(self.history)>=3:
            stable,n=Counter(b for _,b in self.history).most_common(1)[0]
            if n>=3:
                matrix=cache[2] if cache is not None and cache[:2]==(t,stable) else glyph_matrix(gray,stable)
                hit=read_candidate(matrix)
                if hit:
                    f['clock_support']=dict(text=hit[0],score=hit[1],box=stable)
                    return
        if f['regions']['timer']['located']:
            self.refine(gray,box,f)

    def refine(self,gray,box,f):
        # Small clocks lose an entire stroke to a one-pixel anchor error.
        # Align on the leading zero at native resolution. Only supply a
        # secondary hypothesis; chronology still requires adjacent witnesses.
        x,y,r,b=box
        h=b-y
        if not (10<=h<=24 and 3.6*h<r-x<5.1*h):
            return
        if self.aligned:
            l,t,u,v=self.aligned
            if abs(x-l)<h and abs(y-t)<h/2:
                hit=read_candidate(glyph_matrix(gray,self.aligned))
                if hit and hit[1]>=.86:
                    f['clock_support']=dict(text=hit[0],score=hit[1],box=self.aligned)
                    return
        left,top=max(0,x-h),max(0,y-h//2)
        patch=gray[top:b+h//2,left:x+2*h]
        candidates=[]
        for height in range(max(7,round(h*13/19)-2),round(h*13/19)+3):
            k=height/13
            glyph=cv.resize(ZERO,(round(9*k),height))
            if any(a<b for a,b in zip(patch.shape,glyph.shape)):
                continue
            _,q,_,(dx,dy)=cv.minMaxLoc(cv.matchTemplate(patch,glyph,cv.TM_CCOEFF_NORMED))
            if q<.8:
                continue
            l=left+dx-round(4*k)
            t=top+dy-round(3*k)
            for dw in (-2,0,2):
                rect=(l,t,l+round(82*k)+dw,t+round(19*k))
                hit=read_candidate(glyph_matrix(gray,rect))
                if hit and hit[1]>=.85:
                    candidates.append((hit[1],hit[0],rect))
        if candidates:
            score,text,rect=max(candidates)
            if any(v[:5]!=text[:5] and score-q<.025 for q,v,_ in candidates):
                return
            self.aligned=rect
            f['clock_support']=dict(text=text,score=score,box=rect)

    def observe(self,video,f,cache=None):
        raw=getattr(video,'raw',None)
        if raw is None or raw.format.name not in ('yuv420p','yuvj420p','nv12','yuv422p','yuv444p'):
            return
        plane=raw.planes[0]
        gray=np.frombuffer(plane,np.uint8).reshape(-1,plane.line_size)[:raw.height,:raw.width]
        gray=oriented(gray,raw)
        self.sample(gray,f,cache)
        hit=f.get('clock_support')
        if hit:
            verify_digits(gray,hit)


def verify_digits(gray,hit):
    """Resample the same glyphs across rounding offsets, never derive digits from time."""
    l,t,r,b=hit['box']
    if b-t>24:
        return
    votes=Counter()
    for left in (l-1,l):
        for width in range(r-l-2,r-l+3):
            guess=read_candidate(glyph_matrix(gray,(left,t,left+width,b)))
            if guess and guess[0][:5]==hit['text'][:5]:
                votes[guess[0]]+=1
    if votes:
        text,n=votes.most_common(1)[0]
        if n>=3 and 2*n>sum(votes.values()):
            hit['text']=text
            return
    hit['seconds_only']=True
