"""Opt-in sparse diagnostic images plus per-sample CSV."""
from .video import oriented
import csv
import json
import cv2 as cv
from .hud import crop

KINDS=('all','hud','cost','timer','card','state','event')


class Debug:
    def __init__(self,kind,limit=24,interval=.5):
        self.kind=kind
        self.left=limit
        self.interval=interval
        self.next_time=-1
        self.previous=None

    def sample(self,root,raw,a,f,events):
        t=f['t']
        changes=f.get('changes',[None]*3)
        flags=[]
        if not f['visible']:
            flags.append('hud')
        else:
            if f['cost'] is None or f['cost_state']=='drop':
                flags.append('cost')
            if not f['clock']:
                flags.append('timer')
            if f['rotations'] or f['selected'] or 'transition' in f['cards']:
                flags.append('card')
        if self.previous!=f['state']:
            flags.append('state')
        self.previous=f['state']
        if events:
            flags.append('event')
        if self.kind!='all' and self.kind not in flags:
            return
        stem=''
        if self.left and t>=self.next_time:
            stem=f'{t:010.4f}'
            overlay=a.copy()
            for name,rect in f['boxes'].items():
                x,y,r,b=rect
                cv.rectangle(overlay,(x,y),(r,b),(0,255,255),1)
                cv.putText(overlay,name,(x,max(y-2,12)),0,.4,(0,255,255),1)
            images={'raw':oriented(raw.to_ndarray(format='bgr24'),raw),'boxes':overlay}
            images.update({k:crop(a,f['boxes'][k]) for k in ('cards','timer','cost')})
            for name,img in images.items():
                (root/(stem+'-'+name+'.jpg')).write_bytes(cv.imencode('.jpg',img)[1].tobytes())
            self.next_time=t+self.interval
            self.left-=1
        self.writer.writerow([t,f['visible'],f['cost'],f['clock'],*changes,f['state'],
                              '|'.join(flags),json.dumps(events),stem])

    def start(self,fp):
        self.writer=csv.writer(fp)
        self.writer.writerow('pts hud cost timer delta1 delta2 delta3 state flags reasons image_prefix'.split())
