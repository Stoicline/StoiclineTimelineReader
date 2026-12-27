"""Read card badges independently of meter and event detection."""
from pathlib import Path
import cv2 as cv
import numpy as np

with np.load(Path(__file__).with_name('prices.npz')) as data:
    BANK, IDS = data['bank'], data['ids']


def read(image, box):
    x,y,r,b = box
    top = y-round((r-x)*.09)
    if min(x,top)<0 or b<=y or r<=x:
        return [None]*3
    crop = cv.resize(image[top:b,x:r], (201,90))
    gray = cv.cvtColor(crop,cv.COLOR_BGR2GRAY)
    digits=[]
    for start in (0,67,134):
        roi=gray[:37,start+4:start+33]
        scores=np.zeros(10)
        for digit,template in zip(IDS,BANK):
            score=cv.minMaxLoc(cv.matchTemplate(roi,template,cv.TM_CCOEFF_NORMED))[1]
            scores[digit]=max(scores[digit],score)
        first,second=np.sort(scores)[-2:][::-1]
        digits.append(int(scores.argmax()) if first>.83 and first-second>.06 else None)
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
