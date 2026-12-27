"""Relative HUD geometry from two independently detected text/icon anchors."""
from pathlib import Path
import cv2 as cv
import numpy as np

with np.load(Path(__file__).with_name('glyphs.npz'),allow_pickle=False) as data:
    VARIANTS,IDS,RED=data["bank"],data["ids"],data["red"]
    BADGE,CLOCK,DIGITS,EMPTY=(data[key] for key in ('badge','clock','digits','empty'))


def unit(x):
    a=x.astype('float32')
    a-=a.mean(axis=-1,keepdims=True)
    return a/(np.linalg.norm(a,axis=-1,keepdims=True)+1e-6)


BANK=unit(VARIANTS.reshape(-1,117))


def clock(roi):
    a=cv.resize(cv.cvtColor(roi,cv.COLOR_BGR2GRAY),(82,19))
    if a.std()<10:
        return None,0.
    cells=np.stack([a[3:16,x:x+9] for x in (4,13,26,35,49,59,68)])
    sim=unit(cells.reshape(7,-1))@BANK.T
    sim=np.stack([sim[:,IDS==i].max(1) for i in range(10)],axis=1)
    digits=''.join(map(str,sim.argmax(1)))
    score=float(sim.max(1).min())
    if score<.79 or int(digits[2])>5 or np.min(np.diff(np.sort(sim,axis=1)[:,-2:],axis=1))<.018:
        return None,0.
    return digits[:2]+':'+digits[2:4]+'.'+digits[4:],round(score,3)


def meter(roi):
    # Sloped dividers, cyan fill and navy unfilled cells. Reject a covered rail.
    a=cv.resize(roi,(240,12))[3:9].mean(axis=0)
    b,g,r=a.T
    navy=(b>14)&(b>r*1.5)&(g<b*.85)&(g<84)
    dim=np.percentile(b,90)<135 and np.median(b)<40
    blue=(b>(60 if dim else 145))&(g>(42 if dim else 108))&(b>r*1.4)&(g>r*1.25)
    if (blue|navy).mean()<.7:
        return None
    if not blue.any():
        return 0. if navy.mean()>.84 and b.mean()>42 else None
    line=cv.morphologyEx(blue.astype('uint8')[None],cv.MORPH_CLOSE,np.ones((1,5),np.uint8))[0]
    holes=np.flatnonzero(line==0)
    end=int(holes[0]) if len(holes) else 240
    if line[end:].sum()>6 or end==0:
        return None
    return round(end/24,2)
