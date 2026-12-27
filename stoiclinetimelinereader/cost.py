import cv2 as cv
import numpy as np


def colors(a):
    h,s,v = cv.split(cv.cvtColor(a,cv.COLOR_BGR2HSV))
    return (((h>=80)&(h<=128) | (h>=137)&(h<=175)) & (s>85)&(v>125)).astype('uint8')


def read(a):
    # Close narrow gaps between segments, reject disconnected highlights.
    line = (colors(a).mean(axis=0)>.4).astype('uint8')[None,:]
    k = max(3,int(a.shape[1]*.017)|1)
    line = cv.morphologyEx(line,cv.MORPH_CLOSE,np.ones((1,k),np.uint8))[0]
    xs = np.flatnonzero(line)
    if not len(xs):
        # Empty segmented track must retain periodic separators.
        profile=a.mean(axis=(0,2))
        cuts=np.flatnonzero(profile>np.median(profile)+5)
        return 0.0 if a.mean()<95 and 7<=len(cuts)<=13 and np.std(np.diff(cuts))<2 else None
    if xs[0]>.04*len(line):
        return None
    gap = np.flatnonzero(line[xs[0]:]==0)
    end = xs[0]+gap[0] if len(gap) else len(line)
    if line[end:].sum()>.08*len(line):
        return None
    return round(float(10*end/len(line)),2)


def numeral(a):
    """Optional separate integer crop. Reject ambiguous multi-symbol crops."""
    from .timer import norm,templates
    mask=cv.inRange(a,(165,165,165),(255,255,255))
    boxes=sorted(cv.boundingRect(c) for c in cv.findContours(mask,cv.RETR_EXTERNAL,
                                                             cv.CHAIN_APPROX_SIMPLE)[0])
    digits=[]
    for x,y,w,h in boxes:
        if h<max(8,len(a)*.4):
            continue
        dist=np.abs(templates()-norm(mask[y:y+h,x:x+w])).mean(axis=(2,3)).min(axis=1)
        if dist.min()>.16 or np.partition(dist,1)[1]-dist.min()<.04:
            return None
        digits.append(str(dist.argmin()))
    if len(digits)==1 or digits==['1','0']:
        return int(''.join(digits))
    return None
