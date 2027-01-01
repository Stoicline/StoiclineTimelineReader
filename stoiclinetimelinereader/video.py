import av
import platform
import cv2 as cv
from pathlib import Path


def turns(frame):
    angle=getattr(frame,'rotation',0) or 0
    return int(angle//90)%4 if angle%90==0 else 0


def oriented(image,frame):
    # PyAV reports counterclockwise display rotation. Keep native luma
    # as a view so a small clock crop never copies the full source plane.
    import numpy as np
    k=turns(frame)
    return np.rot90(image,k) if k else image


class Video:
    def __init__(self, path):
        self.path = str(path)

    def __enter__(self):
        self.container = c = av.open(self.path)
        try:
            if not c.streams.video:
                raise ValueError('文件中没有视频流')
            self.stream = s = c.streams.video[0]
            s.codec_context.thread_count = 2
            self.origin = s.start_time
            duration = float(s.duration*s.time_base) if s.duration else (
                c.duration/av.time_base if c.duration else None)
            self.info = dict(system=platform.platform(), architecture=platform.machine(),
                             width=s.codec_context.width, height=s.codec_context.height, codec=s.codec_context.name,
                             average_fps=float(s.average_rate) if s.average_rate else None,
                             duration=duration, time_base=str(s.time_base), format=c.format.name)
            return self
        except BaseException:
            c.close()
            raise

    def __exit__(self, *_):
        self.container.close()

    def frames(self, start=0., end=None, hz=10, full=False, burst=None):
        s = self.stream
        if start and self.origin is not None:
            self.container.seek(self.origin+int(start/s.time_base), stream=s, backward=True)
        due = start
        for index,f in enumerate(self.container.decode(s)):
            self.frame_index=index
            self.raw=f
            if f.pts is None:
                raise ValueError('缺少帧 PTS，无法确定时间')
            if self.origin is None:
                self.origin = f.pts
            t = float((f.pts-self.origin)*s.time_base)
            if end is not None and t>=end:
                break
            if t+1e-7 < due:
                continue
            if hz is None:
                pass  # Every presentation timestamp, including VFR.
            elif burst and t<=burst[0]:
                due=t+1/burst[1]
            else:
                due += (int(max(0,t-due)*hz+1e-6)+1)/hz
            swap=turns(f)%2
            width,height=(f.height,f.width) if swap else (f.width,f.height)
            self.info.update(width=width,height=height,rotation=turns(f)*90,
                             encoded_width=f.width,encoded_height=f.height)
            w=width if full else min(960,width)
            h=max(1,round(w*height/width))
            pixels=f.reformat(width=h if swap else w,height=w if swap else h,
                              format='bgr24').to_ndarray()
            yield round(t,6), oriented(pixels,f).copy() if turns(f) else pixels


def extract(path, t, dest):
    with Video(path) as v:
        for pts, a in v.frames(t,full=True):
            with Path(dest).open('xb') as f:
                f.write(cv.imencode('.jpg',a,[cv.IMWRITE_JPEG_QUALITY,97])[1].tobytes())
            return pts
    raise ValueError('该时间后没有可用帧')
