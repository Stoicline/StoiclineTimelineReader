"""Independent scene observations and retrospective boundary decisions."""
from bisect import bisect_right
from collections import deque
from statistics import median
import json
import cv2 as cv
import numpy as np
from .evaluate import seconds


def scene(a):
    thumb=cv.resize(a,(96,54),interpolation=cv.INTER_AREA)
    gray=cv.cvtColor(thumb,cv.COLOR_BGR2GRAY)
    center=gray[14:42,28:68]
    side=gray[:,np.r_[12:27,69:84]]
    panel=float((center>170).mean())
    dark=float(side.mean())
    b,g,r=thumb[15:33,24:72].astype(float).transpose(2,0,1)
    title=float(((r>150)&(r>g*1.25)&(r>b*1.25)).mean())
    return dict(panel=round(panel,3),side=round(dark,1),red_title=round(title,3),
                black=bool(gray.mean()<12),pause=bool(panel>.33 and dark<90))


def boundaries(rows):
    starts=[]
    flags=[]
    history=deque(maxlen=9)
    gap=None
    pending=[]
    for f in rows:
        t=f['t']
        s=f['scene']
        now=seconds(f['clock'])
        if not f['visible']:
            if not starts:
                continue
            if gap is None:
                gap=dict(t=t,black=False,result=0,panel=False)
            gap['black'] |= s['black']
            gap['result']+=int(s['red_title']>.016 and s['side']<65 and not s['pause'])
            gap['panel'] |= s['pause']
            pending.clear()
            continue
        if not starts:
            starts.append(t)
        if gap:
            # A brief cards-only layout hit need not erase loading evidence.
            if gap['result']>=3 and f['cost'] is None and now is None:
                gap.setdefault('weak',t)
                if t-gap['weak']<2:
                    continue
            fresh=f['cost'] is not None and 0<=f['cost']<1.5
            opening=now is not None and now>=179
            cut=t-gap['t']>=1.2
            result=gap['result']>=3
            if cut and (gap['black'] and opening and (fresh or now in (180,240))
                        or result and fresh and (gap['panel'] or gap['black'])):
                starts.append(t)
                history.clear()
                flags.append(dict(t=t,reason='result/loading + opening',confirmed=True))
            elif cut:
                flags.append(dict(t=t,reason='HUD gap',confirmed=False))
            gap=None
        if now is None or s['pause']:
            continue
        if len(history)>=3 and now>median(history)+8:
            if pending and (t-pending[-1][0]>1 or abs(now-pending[-1][1])>4):
                pending.clear()
            pending.append((t,now))
            if len(pending)>=3:
                at=pending[0][0]
                flags.append(dict(t=at,reason='clock jump without scene evidence',confirmed=False))
                history.clear()
                history.extend(v for _,v in pending)
                pending.clear()
        else:
            pending.clear()
            history.append(now)
    return starts,flags


def segment(root,stats,events):
    with (root/'logs/trace.jsonl').open(encoding='utf8') as fp:
        starts,flags=boundaries(map(json.loads,fp))
    stats.update(battles=len(starts),battle_starts=starts,boundary_evidence=flags)
    for e in events:
        e['battle_id']=bisect_right(starts,e['video_timestamp'])
    return starts
