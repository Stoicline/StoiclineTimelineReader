from collections import deque
import cv2 as cv


class Evidence:
    def __init__(self,root,hz,limit,mb,window=.85):
        self.root=root
        self.frames=deque(maxlen=int(hz*max(1.6,window+.65))+4)
        self.limit=limit
        self.cap=int(mb*1024**2)
        self.used=0
        self.files={}
        self.skipped=0

    def push(self,t,a):
        if self.limit and self.cap:
            self.frames.append((t,a))

    def save(self,t,single=False):
        paths=[]
        last=None
        for offset in ([0] if single else [-.23,0,.28]):
            if not self.frames:
                break
            pts,a=min(self.frames,key=lambda item:abs(item[0]-t-offset))
            if abs(pts-t)>.65:
                continue
            thumb=cv.resize(a[360:,480:],(120,45))
            if last is not None and cv.absdiff(last,thumb).mean()<.8:
                continue
            last=thumb
            if pts not in self.files:
                if len(self.files)>=self.limit or self.used>=self.cap:
                    self.skipped+=1
                    continue
                data=cv.imencode('.jpg',a,[cv.IMWRITE_JPEG_QUALITY,83])[1].tobytes()
                if self.used+len(data)>self.cap:
                    self.skipped+=1
                    continue
                name=f'evidence/{pts:012.6f}.jpg'
                (self.root/name).write_bytes(data)
                self.files[pts]=name
                self.used+=len(data)
            if self.files[pts] not in paths:
                paths.append(self.files[pts])
        return paths
