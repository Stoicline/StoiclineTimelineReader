"""Independent HUD anchors, all coordinates in letterboxed canvas space."""
from pathlib import Path
import cv2 as cv
import numpy as np
from . import raid
from .geometry import local_box,inside

with np.load(Path(__file__).with_name('text.npz')) as data:
    TEXT=data['badge']
    TITLE=[data['boss'+k] for k in 'ABCD']


def peak(gray,template,k):
    m=cv.resize(template,None,fx=k,fy=k)
    return cv.minMaxLoc(cv.matchTemplate(gray,m,cv.TM_CCOEFF_NORMED))[1::2]


def track(a):
    """Check support in each of ten cells instead of accepting a single blue patch."""
    b,g,r=cv.resize(a,(100,8))[2:6].astype('float32').mean(0).T
    navy=(b>15)&(b>r*1.35)&(g<b*1.11)
    orange=(r>135)&(r>b*1.5)&(g>70)
    if orange[:5].sum()>=3:
        return .9
    ok=navy | ((b>30)&(b>g*.87)&(g<85)&(r<93))
    return float((ok.reshape(10,10).mean(1)>.55).mean())


def find_meter(a):
    h,w=a.shape[:2]
    left,top=int(.36*w),int(.65*h)
    strip=cv.cvtColor(a[top:,left:],cv.COLOR_BGR2GRAY)
    best=None
    for mark,base in [(raid.BADGE,1.),(TEXT,.875)]:
        for factor in (1.,.95,1.05,.9,1.1,.8,1.2,.7):
            scale=base*factor
            q=cv.resize(mark,None,fx=factor,fy=factor)
            scores=cv.matchTemplate(strip,q,cv.TM_CCOEFF_NORMED)
            # Ignore infeasible anchors BEFORE ranking.
            scores[:,max(0,w-left-round(275*scale)+1):]=-1
            scores[max(0,h-top-round(37*scale)+1):]=-1
            for _ in range(3):
                _,s,_,(x,y)=cv.minMaxLoc(scores)
                if s<.72 or (best and s<=best[0]):
                    break
                rect=local_box((x+left,y+top),(35,25,275,37),scale)
                l,t,r,b=rect
                if inside(rect) and track(a[t:b,l:r])>=.8:
                    best=s,rect,scale
                    break
                scores[max(0,y-6):y+7,max(0,x-10):x+11]=-1
            if best and best[0]>.94:
                return best
    return best


def find_timer(a):
    top=cv.cvtColor(a[:135,480:],cv.COLOR_BGR2GRAY)
    best=None
    for k in (1.,.875,.9,.95,1.05,.8,1.1,.7,1.2):
        s,(x,y)=peak(top,raid.CLOCK,k)
        rect=local_box((x+480,y),(20,1,102,20),k)
        if s>=.78 and inside(rect) and (not best or s>best[0]):
            best=s,rect
    return best


def boss(a):
    # Locate the label independently from the changing HP fill and portrait.
    gray=cv.cvtColor(a[:155,80:600],cv.COLOR_BGR2GRAY)
    best=None
    for template,offset in zip(TITLE,((42,-22,397,-2),(38,-19,361,-3),(56,-23,391,-7),(55,-24,392,-8))):
        for k in (1.,.9,1.1,.8):
            q,(x,y)=peak(gray,template,k)
            rect=local_box((x+80,y),offset,k)
            if inside(rect) and q>.72 and (not best or q>best[0]):
                best=q,rect
        if best and best[0]>.94:
            return best[1]
    if best:
        return best[1]
    # Plain bar without a text label.
    mask=cv.inRange(a[:130],(0,0,150),(140,145,255))
    for c in cv.findContours(mask,cv.RETR_EXTERNAL,cv.CHAIN_APPROX_SIMPLE)[0]:
        x,y,w,h=cv.boundingRect(c)
        if w>180 and 4<=h<=25 and w>10*h and cv.contourArea(c)>.86*w*h:
            return [x,y,x+w,y+h]
    return None


def detail(a):
    edges=cv.Canny(cv.cvtColor(a,cv.COLOR_BGR2GRAY),55,140)
    return sum(int(np.mean(p>0)>.023) for p in np.array_split(edges,3,axis=1))


def find_hand(a):
    # Independent fallback: three circular cost badges at an equal pitch.
    gray=cv.cvtColor(a[300:500,400:],cv.COLOR_BGR2GRAY)
    edge=cv.Canny(gray,60,130)
    ring=np.zeros((26,26),np.uint8)
    cv.circle(ring,(13,13),11,255,2)
    best=None
    for k in (1.,.875,.8,.7,1.1,1.2):
        d=round(76*k)
        response=cv.matchTemplate(edge,cv.resize(ring,None,fx=k,fy=k),cv.TM_CCORR_NORMED)
        response=cv.dilate(response,np.ones((3,3),np.uint8))
        votes=np.minimum.reduce([response[:,:-2*d],response[:,d:-d],response[:,2*d:]])
        _,s,_,(x,y)=cv.minMaxLoc(votes)
        box=local_box((400+x,300+y),(-5,8,223,88),k)
        if s>.37 and box[0]>.55*a.shape[1] and box[3]>.76*a.shape[0] and inside(box) and (best is None or s>best[0]):
            best=s,box
    return best


def split_rail(a):
    """Current-frame fallback for an HP bar split by its pale numeric label."""
    hsv=cv.cvtColor(a[:135],cv.COLOR_BGR2HSV)
    mask=cv.inRange(hsv,(0,90,110),(179,255,255))
    strokes=cv.morphologyEx(mask,cv.MORPH_OPEN,np.ones((3,28),np.uint8))
    contours=cv.findContours(strokes,cv.RETR_LIST,cv.CHAIN_APPROX_SIMPLE)[0]
    bars=[]
    for contour in contours:
        x,y,w,h=cv.boundingRect(contour)
        if w>=55 and 4<=h<=19 and 8<y<130:
            bars.append((x,y,w,h))
    hits=[]
    for x,y,w,h in bars:
        for u,v,z,b in bars:
            if not (40<u-x-w<154 and abs(y-v)<4 and abs(h-b)<5 and 220<u+z-x<415):
                continue
            center=hsv[y:y+h,x+w:u]
            label=(center[:,:,1]<90)&(center[:,:,2]>135)
            if .045<label.mean()<.75 and label.any(axis=0).mean()>.30:
                hits.append([x,min(y,v),u+z,max(y+h,v+b)])
    return hits[0] if len(hits)==1 else None
