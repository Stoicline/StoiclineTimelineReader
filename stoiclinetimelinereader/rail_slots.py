"""Measure periodic slot boundaries and the end cap independently of the fill."""
import numpy as np

def measure(image,box):
    x,y,r,b=map(int,box)
    w=r-x
    if x<0 or y<0 or w<110 or b-y<5 or b>len(image):return None
    band=image[y+(b-y)//3:b-(b-y)//3,x:min(image.shape[1],r+w//2)]
    if band.size==0:return None
    blue,green,red=band.mean(0).T
    # Filled and empty cells have different colours. Look for the local
    # contrast of a divider, with either sign, between similar neighbours.
    line=blue
    dx=max(3,round(w*.018))
    a,c=np.roll(line,dx),np.roll(line,-dx)
    score=np.maximum(0,abs(line-(a+c)/2)-.55*abs(a-c))
    score[:dx]=score[-dx:]=0
    starts=np.flatnonzero((score>=np.roll(score,1))&(score>np.roll(score,-1))&(score>22))
    if len(starts)<5:return None
    best=None
    for pitch in starts[(starts>w*.063)&(starts<w*.14)]:
        for d in np.arange(pitch-1.5,pitch+1.6,.25):
            if d<9:continue
            expect=d*np.arange(1,int(w/d)+1)
            err=abs(expect[:,None]-starts)
            pts=starts[err.argmin(1)]
            good=err.min(1)<d*.13
            if good.sum()<max(5,len(expect)*.7):continue
            rank=good.sum()-float(err.min(1)[good].mean())*.3
            if best is None or rank>best[0]:
                best=rank,np.median(pts[good]/np.arange(1,len(expect)+1)[good])
    if best is None:return None
    pitch=best[1]
    # Require a sustained transition out of the blue rail, not a divider.
    inside=(blue>red*1.18)&(blue>green*1.04)&(blue>45)
    gap=max(4,round(.36*pitch))
    stops=np.flatnonzero(np.convolve(inside.astype(int),np.ones(gap),'valid')==0)
    stops=stops[stops>w*.8]
    if not len(stops):return None
    end=int(stops[0])
    units=end/pitch
    capacity=round(units*2)/2
    if abs(units-capacity)>.16:return None
    # Measure only the connected fill. A bright spot after a long gap
    # cannot add a whole slot. Keep negative observations on the signed path.
    bright=(blue[:end]>140)&(green[:end]>100)&(blue[:end]>red[:end]*1.35)
    runs=np.flatnonzero(np.convolve(bright.astype(int),np.ones(gap),'valid')==0)
    tip=int(runs[0]) if len(runs) else end
    fill=None
    if tip>0 and not bright[tip:].any():
        fill=capacity if tip==end else round(float(tip/pitch),2)
    return dict(capacity=capacity,pitch=round(float(pitch),3),end=end,fill=fill)
