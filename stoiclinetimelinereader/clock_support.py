"""Secondary visual clock hypotheses. Never modify detector or battle inputs."""
from collections import deque,Counter
import numpy as np
from .native_clock import glyph_matrix


def read_candidate(scores):
    if scores is None:
        return
    # Choose one baseline for all seven digits. A weak glyph is only useful
    # if its alternatives separate and the whole line fits exceptionally well.
    line=scores[scores.max(2).mean(1).argmax()]
    values=np.sort(line,axis=1)
    best=values[:,-1]
    margin=best-values[:,-2]
    if min(best)<.64 or best.mean()<.82 or best[0]<.88 or min(margin[:4])<.012:
        return
    s=''.join(map(str,line.argmax(1)))
    if not s.startswith('0') or int(s[1])>4 or int(s[2])>5:
        return
    return s[:2]+':'+s[2:4]+'.'+s[4:],round(float(best.mean()),3)


class Support:
    def __init__(self):
        self.history=deque(maxlen=40)

    def sample(self,gray,f,cache=None):
        if not f['visible'] or f['source']!='raid' or f['scene']['pause']:
            return
        t=f['t']
        while self.history and t-self.history[0][0]>4:
            self.history.popleft()
        box=tuple(round(v) for v in f['regions']['timer']['raw_box'])
        if f['regions']['timer']['located'] and 3.6<(box[2]-box[0])/max(1,box[3]-box[1])<5.1:
            self.history.append((t,box))
        if any('.' in v and v.startswith('0') and v[1] in '01234' for v,q in f.get('clock_candidates',[])):
            return
        if len(self.history)<3:
            return
        stable,n=Counter(b for _,b in self.history).most_common(1)[0]
        if n<3:
            return
        matrix=cache[2] if cache is not None and cache[:2]==(t,stable) else glyph_matrix(gray,stable)
        hit=read_candidate(matrix)
        if hit:
            f['clock_support']=dict(text=hit[0],score=hit[1],box=stable)

    def observe(self,video,f,cache=None):
        raw=getattr(video,'raw',None)
        if raw is None or raw.format.name not in ('yuv420p','yuvj420p','nv12','yuv422p','yuv444p'):
            return
        plane=raw.planes[0]
        gray=np.frombuffer(plane,np.uint8).reshape(-1,plane.line_size)[:raw.height,:raw.width]
        self.sample(gray,f,cache)
