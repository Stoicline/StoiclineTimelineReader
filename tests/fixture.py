"""Geometric HUD only. No game footage or game assets."""
import sys
import av
import cv2 as cv
import numpy as np
from fractions import Fraction


def scene(t, cost=None, chosen=None, cards=None, clock=None):
    a = np.full((540,960,3), (65,58,46), np.uint8)
    cv.circle(a, (int(t*100)%800+60,235), 54, (85,85,85), -1)
    if cost is None:
        cost = min(10, 6+t%6) - (3 if t%6>=2 else 0) - (2 if t%6>=4 else 0)
    if cards is None:
        cards = [int((t+4)//6),int((t+2)//6),0]
    cv.rectangle(a,(220,25),(705,34),(30,55,239),-1)
    sec = int(240-t) if clock is None else clock
    cv.putText(a,'%d:%02d'%divmod(sec,60),(805,51),0,1,(255,255,255),2,cv.LINE_AA)
    for i,n in enumerate(cards):
        x = 666+i*90
        cv.rectangle(a,(x,405),(x+80,489),(170,92,38),-1)
        cv.rectangle(a,(x,405),(x+80,489),(0,255,255) if chosen==i else (255,255,255),4)
        cv.putText(a,'AX'[n%2],(x+12,470),0,2.3,(255,255,255),6)
    a[505:517,640:930] = (32,28,26)
    a[505:517,640:640+round(29*cost)] = (255,213,38)
    for x in range(640,930,29):
        a[505:517,x:x+1] = 40
    cv.rectangle(a,(639,504),(930,517),(250,250,250),1)
    return a


def make(path, seconds=6, width=960, vfr=False):
    with av.open(str(path),'w') as out:
        s = out.add_stream('libx264',rate=30)
        s.codec_context.width,s.codec_context.height = width,width*9//16
        s.codec_context.pix_fmt='yuv420p'
        s.codec_context.options={'preset':'ultrafast','crf':'20','threads':'2','tune':'zerolatency'}
        for i in range(seconds*30):
            if vfr and i%5==1:
                continue
            a = scene(i/30)
            if width!=960:
                a=cv.resize(a,(s.codec_context.width,s.codec_context.height))
            f=av.VideoFrame.from_ndarray(a,format='bgr24')
            f.pts,f.time_base=i,Fraction(1,30)
            out.mux(s.encode(f))
        out.mux(s.encode())


if __name__=='__main__':
    cv.setNumThreads(1)
    make(sys.argv[1],int(sys.argv[2]),int(sys.argv[3]))
