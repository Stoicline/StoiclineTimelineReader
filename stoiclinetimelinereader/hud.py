import json
from pathlib import Path
import cv2 as cv
import numpy as np
from . import timer, cost, raid

DEFAULT = dict(cost=[640,505,930,517],cards=[661,402,931,493],
               timer=[772,6,924,78],boss=[175,12,758,62])


from .geometry import bounds,Mapping,inside,local_box
from . import regions,signed
from collections import deque


def normalize(frame):
    size=frame.shape[1::-1]
    return Mapping(size,size,bounds(frame)).render(frame)


def crop(a,box):
    x,y,r,b=box
    return a[y:b,x:r]


def config(path):
    boxes=json.loads(Path(path).read_text(encoding='utf8'))
    for key in [*DEFAULT]+(['digit'] if 'digit' in boxes else []):
        x,y,r,b=boxes[key]
        if not (all(type(v)==int for v in boxes[key]) and 0<=x<r<=960 and 0<=y<b<=540
                and r-x>=6 and b-y>=3):
            raise ValueError('无效区域 '+key)
    return boxes


def calibrate(a,path):
    boxes={}
    try:
        for key in DEFAULT:
            x,y,w,h=cv.selectROI(key,a,False,False)
            if not w or not h:
                raise ValueError('取消校准')
            boxes[key]=[x,y,x+w,y+h]
            cv.destroyWindow(key)
    finally:
        cv.destroyAllWindows()
    with Path(path).open('x',encoding='utf8') as f:
        json.dump(boxes,f,indent=2)


def rail(a):
    boxes=DEFAULT.copy()
    strip=a[452:535,465:955]
    mask=cv.inRange(strip,(151,151,151),(255,255,255))
    candidates=[]
    for c in cv.findContours(mask,cv.RETR_LIST,cv.CHAIN_APPROX_SIMPLE)[0]:
        x,y,w,h=cv.boundingRect(c)
        if 145<w<455 and 6<h<30 and w>9*h:
            roi=strip[y+1:y+h-1,x+1:x+w-1]
            if cost.colors(roi[:,:10]).mean()>.2 or roi.mean()<95:
                candidates.append((abs(w-292)+abs(y-52),x+466,y+453,w-2,h-2))
    if not candidates:
        return None
    _,x,y,w,h=min(candidates)
    k=w/290
    boxes['cost']=[x,y,x+w,y+h]
    boxes['cards']=[x+round(21*k),max(0,y-round(103*k)),min(960,x+w+1),y-round(12*k)]
    return boxes


class HUD:
    def __init__(self,manual=None):
        self.manual=manual
        self.boxes=(manual or DEFAULT).copy()
        self.source='manual' if manual else 'prior'
        self.last={}
        self.next_search={}
        self.fine=False
        self.anchor_time=-10
        self.timer_time=-10
        self.t=-.1
        self.spans=deque(maxlen=25)

    def due(self,key,interval):
        if self.t<self.next_search.get(key,-1):
            return False
        self.next_search[key]=self.t+interval
        return True

    def observe(self,a,t=None,*,side_padded=False):
        self.t=self.t+.1 if t is None else t
        b=self.boxes.copy()
        found={}
        def mark(key,ok,score,reason):
            if ok and key!='boss':
                self.last[key]=self.t
            last=self.last.get(key)
            state='confirmed' if ok else ('missing' if last is None else
                  ('occluded' if self.t-last<=.6 else 'expired'))
            found[key]=dict(box=b[key],located=bool(ok),status=state,
                score=round(float(score),3) if ok else 0.,last_reliable=last,
                basis=reason,failure=None if ok else 'insufficient '+reason)

        fresh=self.t-self.last.get('cost',-10)<.6
        if not self.manual and self.due('cost',1.2 if fresh else .3):
            candidate=rail(a)
            hit=regions.find_meter(a) if not candidate else None
            if hit:
                self.anchor_time=self.t
                _,rect,k=hit
                b['cost']=rect
                hand=local_box(rect[:2],(16,-81,244,-1),k)
                if inside(hand):
                    b['cards']=hand
                self.source='raid'
            elif candidate:
                for key in ('cost','cards'):
                    b[key]=candidate[key]
                self.source='rail'
            elif self.t-self.anchor_time>1.4:
                self.source='prior'
        bar=crop(a,b['cost'])
        structured=self.source=='raid'
        support=regions.track(bar)
        reading=None
        if structured:
            digit,quality=signed.number(a,b['cost'])
            ratio=signed.span(bar)
            if ratio and digit is not None:
                self.spans.append(ratio)
            scale=max(1.,float(np.median(self.spans))) if self.spans else 1.
            reading=signed.read(bar,digit,scale)
            if side_padded and not self.manual and reading['bar'] is None and support>=.8:
                # Reprojection can leave a few dark pixels before the cyan
                # run. Retry locally without moving the stored HUD anchor.
                retry=signed.offset_read(bar,digit,scale)
                if retry is not None:
                    reading=retry
            reading.update(number_score=quality,width_ratio=scale)
            if (reading['bar']==10 and scale==1):
                reading['extension']=signed.extended(a,b['cost'])
            value=None if reading['conflict'] and quality>=.975 else reading['bar']
            if digit is not None and value is not None:
                support=max(.85,support)
        else:
            value=cost.read(bar)
        if 'digit' in b:
            digit=cost.numeral(crop(a,b['digit']))
            if digit is not None:
                if value is None:
                    value=float(digit)
                elif not digit-.12<=value<=digit+1.12:
                    value=None
        ok=(support>=.8 and self.t-self.anchor_time<=1.5 if structured else value is not None) and self.source!='prior'
        if not ok and structured and reading['fill']=='orange' and digit is not None and digit<0 and quality>.87 and not reading['conflict'] and value is not None:
            # Distinguish current signed evidence from an expired box.
            ok=True
            support=quality
        if not ok:
            value=None
        mark('cost',ok,support if structured else .85,'segmented track' if structured else self.source)

        found['cost']['readable']=value is not None
        timer_hit=None
        if not self.manual and self.due('timer',1. if self.fine else .35):
            timer_hit=hit=regions.find_timer(a)
            self.fine=bool(hit)
            if hit:
                self.timer_time=self.t
                if max(abs(x-y) for x,y in zip(hit[1],b['timer']))>5:
                    b['timer']=hit[1]
            else:
                b['timer']=DEFAULT['timer']
        clock,score=(raid.clock if self.fine else timer.read)(crop(a,b['timer']))
        if self.fine and not clock:
            x,y,r,h=b['timer']
            if self.due('fine_search',.3):
                # Search pixel rounding around the independently located icon.
                _,base=timer_hit or regions.find_timer(a) or (0,b['timer'])
                x,y,r,h=base
                for dx,dw in ((0,0),(-1,1),(1,2),(0,1),(1,0),(-1,2)):
                    for dy,dh in ((0,0),(0,1),(-1,1),(-1,0),(1,0),(2,0),(3,0)):
                        test=[x+dx,y+dy,r+dx+dw,h+dy+dh]
                        if inside(test):
                            candidate_time,q=raid.clock(crop(a,test))
                            if q>score:
                                clock,score=candidate_time,q
                                b['timer']=test
                    if score>.93:
                        break
        if self.manual and not clock:
            clock,score=raid.clock(crop(a,b['timer']))
        timer_ok=bool(clock) or (self.fine and self.t-self.timer_time<=1 and
                  crop(a,b['timer']).std()>20)
        mark('timer',timer_ok,score if clock else .65,'digit match' if clock else 'clock anchor')
        found['timer']['readable']=bool(clock)
        # The optional boss title is expensive to find on layouts without
        # one. Keep the normal polling interval even on a miss. If the cards
        # actually need this anchor, check immediately instead.
        needs_anchor=structured and fresh and not ok and not timer_ok
        if self.due('boss',.4) or (needs_anchor and self.hp is None):
            self.hp=regions.boss(a)
            self.hp_time=self.t
        hp=self.hp
        if hp and crop(a,hp).std()<5 and self.t>self.hp_time:
            hp=None
        split=None
        if not hp and not self.manual and structured and ok:
            split=regions.split_rail(a)
            hp=split
        if self.manual:
            hp=b['boss'] if hp and hp[0]<b['boss'][2] and hp[2]>b['boss'][0] else None
        if hp:
            b['boss']=hp
        if hp:
            self.last['boss']=self.t if split else self.hp_time
        mark('boss',bool(hp),.7 if split else .78,'split rail and digits' if split else 'boss label or solid bar')

        if not self.manual and not fresh and not ok and self.due('cards',.35):
            rings=regions.find_hand(a)
            if rings and (clock or rings[0]>.44):
                b['cards']=rings[1]
                self.last_ring=self.t
        hand=crop(a,b['cards'])
        count=regions.detail(hand)
        rings_recent=self.t-getattr(self,'last_ring',-10)<.5
        anchored=ok or rings_recent or self.manual is not None or (
            structured and fresh and (timer_ok or hp is not None))
        cards=count>=2 and anchored
        mark('cards',cards,count/3,'badge triplet and edges' if rings_recent else 'layout and edges')
        found["cards"]["readable"]=bool(cards and count==3)
        self.boxes=b
        visible=bool(ok or cards)
        return dict(visible=visible,cost_observation=reading,cost=value,clock=clock,clock_score=score,boss=bool(hp),
                    boxes=b,regions=found,source='raid' if rings_recent and not ok else self.source),hand
