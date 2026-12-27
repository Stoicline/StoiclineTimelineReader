from functools import lru_cache
import cv2 as cv
import numpy as np


def norm(mask):
    x,y,w,h=cv.boundingRect(mask)
    return cv.resize(mask[y:y+h,x:x+w],(18,28),interpolation=cv.INTER_AREA).astype('float32')/255


@lru_cache
def templates():
    out=[]
    for i in range(10):
        variants=[]
        for font in (0,cv.FONT_HERSHEY_DUPLEX):
            a=np.zeros((42,40),np.uint8)
            cv.putText(a,str(i),(4,32),font,1,255,2,cv.LINE_AA)
            variants.append(norm(cv.threshold(a,145,255,0)[1]))
        out.append(variants)
    return np.array(out)


def read(a):
    m=cv.inRange(a,(160,160,160),(255,255,255))
    boxes=sorted(cv.boundingRect(c) for c in cv.findContours(m,cv.RETR_EXTERNAL,
                                                             cv.CHAIN_APPROX_SIMPLE)[0])
    digits=[b for b in boxes if b[3]>=max(8,len(a)*.21) and .15<b[2]/b[3]<1.1]
    if len(digits) not in (3,4):
        return None,0.
    left, right=digits[-3],digits[-2]
    if not any(left[0]+left[2]<=x<right[0] and h<left[3]*.5 for x,y,w,h in boxes):
        return None,0.
    result=''
    score=1.
    for x,y,w,h in digits:
        d=np.abs(templates()-norm(m[y:y+h,x:x+w])).mean(axis=(2,3)).min(axis=1)
        result+=str(d.argmin())
        score=min(score,1-float(d.min()))
    if score<.77 or int(result[-2:])>=60:
        return None,0.
    return result[:-2]+':'+result[-2:],round(score,3)
