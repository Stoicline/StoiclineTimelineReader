"""Continuous pixel-edge coordinates. Boxes are half-open throughout."""
from dataclasses import dataclass
from collections import deque
import cv2 as cv
import numpy as np


@dataclass(frozen=True)
class Mapping:
    raw: tuple
    decoded: tuple
    content: tuple
    canvas: tuple=(960,540)

    def affine(self,space):
        w,h=self.decoded
        x,y,r,b=self.content
        u,v=self.canvas
        k=min(u/(r-x),v/(b-y))
        if space=='raw':
            return self.raw[0]/w,self.raw[1]/h,0,0
        if space=='decoded':
            return 1,1,0,0
        if space=='content':
            return 1,1,-x,-y
        if space in ('canvas','evidence'):
            return k,k,(u-k*(r+x))/2,(v-k*(b+y))/2
        raise ValueError(space)

    def point(self,p,source,target):
        a,b,x,y=self.affine(source)
        c,d,u,v=self.affine(target)
        return ((p[0]-x)*c/a+u,(p[1]-y)*d/b+v)

    def box(self,rect,source,target):
        return self.point(rect[:2],source,target)+self.point(rect[2:],source,target)

    def render(self,frame):
        k,_,x,y=self.affine('canvas')
        l,t,r,b=self.content
        u,v=self.canvas
        roi=frame[t:b,l:r]
        w,h=round(k*(r-l)),round(k*(b-t))
        if roi.shape[:2]!=(h,w):
            roi=cv.resize(roi,(w,h),interpolation=cv.INTER_AREA if k<1 else cv.INTER_LINEAR)
        if (w,h)==self.canvas:
            return roi
        return cv.copyMakeBorder(roi,(v-h)//2,(v-h+1)//2,(u-w)//2,(u-w+1)//2,cv.BORDER_CONSTANT)


def local_box(origin,rect,scale=1):
    return [round(origin[i%2]+z*scale) for i,z in enumerate(rect)]


def inside(rect,shape=(540,960)):
    l,t,r,b=rect
    return 0<=l<r<=shape[1] and 0<=t<b<=shape[0]


def bounds(frame):
    h,w=frame.shape[:2]
    gray=cv.cvtColor(frame,cv.COLOR_BGR2GRAY)
    def trim(a):
        # Ignore small overlays. Require dark support across most of each edge.
        sparse=a[:,::max(1,a.shape[1]//160)].astype('float32')
        dark=(sparse<17).mean(1)>.88
        flat=np.minimum(sparse,32).std(1)<10
        bad=dark & flat
        ix=np.flatnonzero(~bad)
        if not len(ix):
            return 0,len(a)
        lo,hi=int(ix[0]),int(ix[-1]+1)
        if hi-lo<len(a)*.54 or abs(lo+hi-len(a))>.09*len(a):
            return 0,len(a)
        # A dimmed menu often darkens only the bottom few scanlines.
        # Require both edges for small trims; allow truly black single bars.
        if abs(lo+hi-len(a))>2:
            if lo<2 and hi<len(a) and np.median(sparse[hi:])>4:
                hi=len(a)
            if len(a)-hi<2 and lo and np.median(sparse[:lo])>4:
                lo=0
        return lo if lo>=2 else 0,hi if len(a)-hi>=2 else len(a)
    y,b=trim(gray)
    x,r=trim(gray[y:b].T)
    return x,y,r,b


class Viewport:
    def __init__(self):
        self.history=deque(maxlen=5)
        self.current=None
        self.size=None

    def project(self,frame,raw=None):
        size=frame.shape[1::-1]
        if size!=self.size:
            self.size=size
            self.current=(0,0,*size)
            self.history.clear()
        self.history.append(bounds(frame))
        if len(self.history)>=3:
            votes=np.array(self.history)
            median=np.median(votes,axis=0).astype(int)
            if (np.abs(votes-median).max(1)<=2).sum()>=3:
                if np.max(np.abs(median-self.current))>2:
                    self.current=tuple(map(int,median))
        m=Mapping(raw or size,size,self.current)
        return m.render(frame),m
