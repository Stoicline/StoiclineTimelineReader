import cv2 as cv
import numpy as np


class Cards:
    def __init__(self,threshold=.43):
        self.threshold=threshold
        self.refs = [None]*3
        self.pending = [None]*3

        self.flash=[-10.]*3
        self.masked=[]

    def raid(self,region,t=0.):
        self.masked=[]
        self.lettering={}
        from .raid import EMPTY,RED
        hand=cv.resize(region,(228,80))
        gray=cv.cvtColor(hand,cv.COLOR_BGR2GRAY)
        states,rotations,self.changes=[],[],[]
        selected=None
        for i in range(3):
            x=i*76
            patch=gray[8:55,x+8:x+66]
            shape=cv.resize(patch,(16,16)).astype('float32')
            shape=(shape-shape.mean())/(shape.std()+1)
            ref=self.refs[i]
            change=float(np.mean(abs(shape-ref))) if ref is not None else None
            self.changes.append(round(change,4) if change is not None else None)
            roi=gray[:64,x:x+76]
            match=cv.matchTemplate(roi,EMPTY[10:36,1:54],cv.TM_CCOEFF_NORMED)
            empty=match.max()
            red=cv.inRange(hand[53:65,x:x+69],(0,0,110),(115,115,255))
            # Touch overlay can cover the first EMPTY frames. Only accept
            # residual lettering immediately AFTER the overlay recedes.
            b,g,r=hand[8:55,x+8:x+66].astype('float32').transpose(2,0,1)
            if ((b>180)&(b>r+50)&(g>85)).mean()>.35:
                self.flash[i]=t
            partial=0<t-self.flash[i]<=.3 and empty>.47 and patch.std()<40
            if partial or (empty>.52 and patch.std()<30):
                if partial:
                    self.masked.append(i+1)
                if self.pending[i]!='empty':
                    self.lettering[str(i+1)]=empty_detail(roi,EMPTY[10:36,1:54],match)
                    rotations.append(i+1)
                self.pending[i]='empty'
                state='empty'
            elif (red>0).mean()>.26 and cv.matchTemplate(gray[46:,x:x+76],RED,cv.TM_CCOEFF_NORMED).max()>.47:
                selected=i+1
                state='selected'
            elif patch.std()<9:
                state='obscured'
            else:
                state='transition' if change is not None and change>self.threshold else (
                    'gray' if cv.cvtColor(hand[8:55,x+8:x+66],cv.COLOR_BGR2HSV)[:,:,1].mean()<40 else 'normal')
                self.pending[i]=None
                self.refs[i]=shape
            states.append(state)
        return states,rotations,selected

    def observe(self, region):
        self.changes=[]
        states, rotations, selected = [], [], None
        for i,card in enumerate(np.array_split(region,3,axis=1)):
            a = cv.resize(card,(48,48))
            h,s,v = cv.split(cv.cvtColor(a,cv.COLOR_BGR2HSV))
            ring = ((h>=17)&(h<=39)&(s>135)&(v>170))
            ring[7:-7,7:-7]=False
            gray = cv.cvtColor(a[8:-8,8:-8],cv.COLOR_BGR2GRAY)
            shape = cv.resize(gray,(16,16),interpolation=cv.INTER_AREA).astype('float32')
            shape = (shape-shape.mean())/(shape.std()+1)
            ref = self.refs[i]
            change=float(np.mean(abs(ref-shape))) if ref is not None else None
            self.changes.append(round(change,4) if change is not None else None)
            if gray.std()<7:
                state='obscured'
            elif ring.mean()>.075:
                selected=i+1
                state='selected'
            elif ref is not None and change>self.threshold:
                old=self.pending[i]
                if old is not None and np.mean(abs(old-shape))<.27:
                    rotations.append(i+1)
                    self.refs[i]=shape
                    self.pending[i]=None
                    state='rotated'
                else:
                    self.pending[i]=shape
                    state='transition'
            else:
                self.refs[i]=shape
                self.pending[i]=None
                state='gray' if s.mean()<28 else 'normal'
            states.append(state)
        return states, rotations, selected

def fingerprint(hand):
    g=cv.cvtColor(cv.resize(hand,(228,80)),cv.COLOR_BGR2GRAY)
    a=np.stack([p[12:56,10:66].flatten() for p in np.hsplit(g,3)]).astype('float32')
    a-=a.mean(1,keepdims=True)
    return a/(np.linalg.norm(a,axis=1,keepdims=True)+1e-6)


def same_hand(previous,current):
    return previous is not None and current is not None and ((previous*current).sum(1)>.65).sum()>=2


def empty_detail(card,template,match):
    """Remove each scanline's DC level so a panel edge cannot mimic lettering."""
    _,peak,_,(x,y)=cv.minMaxLoc(match)
    h,w=template.shape
    roi=card[y:y+h,x:x+w]
    def strokes(a):
        pixels=a.astype('float32')
        return pixels-pixels.mean(axis=1,keepdims=True)
    a,b=strokes(roi),strokes(template)
    score=float(np.sum(a*b)/(np.linalg.norm(a)*np.linalg.norm(b)+1.e-6))
    return dict(x=x,y=y,score=round(peak,3),strokes=round(score,3),
                mean=round(float(roi.mean()),1))


def letter_filters():
    """Small scale bank for the displaced hand in the residual debit scan."""
    from .raid import EMPTY
    for scale in (.9,1.,1.1):
        tpl=cv.resize(EMPTY[10:36,1:54],None,fx=scale,fy=scale).astype('float32')
        yield tpl-cv.GaussianBlur(tpl,(0,0),1.6)


def letter_sample(tile,filters):
    a=tile.astype('float32')
    high=a-cv.GaussianBlur(a,(0,0),1.6)
    score,x,y=max((q,x,y) for _,q,_,(x,y) in (
        cv.minMaxLoc(cv.matchTemplate(high,tpl,cv.TM_CCORR_NORMED)) for tpl in filters))
    # Store only the central icon; adjacent cards can protrude into this ROI.
    icon=cv.resize(a[4:38,18:60],(16,12))
    return score,x,y,icon


def faint_cycle(samples,t):
    """Isolated, persistent payment required separately by the caller."""
    def same(a,b):
        x=a-a.mean()
        y=b-b.mean()
        return (x*y).mean()>.72*x.std()*y.std()
    before=[a for u,(q,x,y,a) in samples if -.22<=u-t<0 and a.std()>17 and q<.33]
    if len(before)<2 or not same(*before[-2:]):
        return None
    hits=[(u,x,y,a) for u,(q,x,y,a) in samples if .03<u-t<=.53 and q>=.36 and
          4<=x<=29 and 8<=y<=30 and not same(a,before[-1])]
    for start,x,y,_ in hits:
        run=[u for u,j,k,_ in hits if 0<=u-start<=.21 and abs(j-x)<=2 and abs(k-y)<=2]
        if len(run)<3 or run[-1]-start<.064:
            continue
        after=[(u,a) for u,(q,_,_,a) in samples if u>run[-1] and q<.31 and a.std()>14]
        for (u,a),(v,b) in zip(after,after[1:]):
            if v-u<=.075 and same(a,b) and not same(a,hits[0][-1]):
                return dict(first=start,last=run[-1],refill=v,support=len(run))
    return None
