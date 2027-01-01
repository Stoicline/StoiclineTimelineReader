"""Read card badges independently of meter and event detection."""
from pathlib import Path
import cv2 as cv
import numpy as np

with np.load(Path(__file__).with_name('prices.npz')) as data:
    BANK, IDS = data['bank'], data['ids']


def read(image, box):
    values=_read(image,box)
    x,y,r,b=box
    # Subpixel rounding at the card-row anchor changes small glyphs.
    # Retry only unread slots. Require agreement at two additional scales.
    missing=[i for i,v in enumerate(values) if v is None]
    if not missing or r-x<80:
        return values
    votes={i:[] for i in missing}
    for delta in (-.05,.025,-.0375,.0375):
        edge=r+round(delta*(r-x))
        if edge>image.shape[1]:
            continue
        retry=_read(image,(x,y,edge,b),missing)
        for i in missing:
            if retry[i] is not None:
                votes[i].append(retry[i])
        if all(len(v)>=2 for v in votes.values()):
            break
    for i,v in votes.items():
        if len(v)>=2 and len(set(v))==1:
            values[i]=v[0]
    return values


def _read(image,box,slots=(0,1,2)):
    x,y,r,b = box
    top = y-round((r-x)*.23)
    if min(x,top)<0 or b<=y or r<=x:
        return [None]*3
    crop = cv.resize(image[top:b,x:r], (201,118))
    gray = cv.cvtColor(crop,cv.COLOR_BGR2GRAY)
    # The selected card lifts above the resting row. Keep the old scale and
    # pool matches separately by slot so a neighbour cannot steal the vote.
    left=67*min(slots)
    right=67*max(slots)+37
    scores=np.zeros((3,10))
    for digit,template in zip(IDS,BANK):
        hits=cv.matchTemplate(gray[:65,left:right],template,cv.TM_CCOEFF_NORMED)
        for i in slots:
            start=i*67-left
            peak=cv.minMaxLoc(hits[:,start:start+38-template.shape[1]])[1]
            scores[i,digit]=max(scores[i,digit],peak)
    digits=[]
    for row in scores:
        first,second=np.sort(row)[-2:][::-1]
        digits.append(int(row.argmax()) if first>.83 and first-second>.06 else None)
    return digits


def before(samples,t,battle,slot,previous):
    if slot not in (1,2,3):
        return None
    seen=[]
    for u,b,values,reset in reversed(samples):
        if u>=t: continue
        if b!=battle or t-u>.55 or u<=previous or slot in reset: break
        value=values[slot-1]
        if value is None: continue
        if not seen and t-u>.25: break
        if seen and value!=seen[0]: break
        seen.append(value)
    return seen[0] if len(seen)>=2 else None
