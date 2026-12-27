"""HUD-only zero badge, repeat counter and skill banner evidence."""
from collections import deque
from pathlib import Path
import cv2 as cv
import numpy as np

with np.load(Path(__file__).with_name('markers.npz')) as bank:
    ZERO=bank['zero']
    COUNT=bank['counter']


def visual(a,box):
    x,y,r,b=box
    k=(r-x)/200
    # Include lifted badges above the normal hand.
    roi=a[max(0,y-round(28*k)):b,x:min(a.shape[1],r+round(17*k))]
    gray=cv.resize(cv.cvtColor(roi,cv.COLOR_BGR2GRAY),(217,98))
    def peak(patch,templates):
        return max(round(cv.minMaxLoc(cv.matchTemplate(patch,q,cv.TM_CCOEFF_NORMED))[1],3) for q in templates)
    scores=[(peak(gray[:47,s:s+44],ZERO),peak(gray[50:93,s+39:s+83],COUNT)) for s in (0,67,134)]
    blue,green,red=cv.split(a[65:160,:245])
    stripe=(blue>190)&(green>127)&(green<207)&(red<65)
    banner=bool((stripe.sum(1)>60).sum()>=2)
    return scores,banner




class Activations:
    def __init__(self):
        self.samples=deque(maxlen=96)
        self.last_banner=False
        self.used=[-10.]*3

    def observe(self,f):
        scores,banner=f.get('markers',([(0.,0.)]*3,False))
        self.samples.append((f['t'],scores,banner and not self.last_banner,
                             f['selected'],f['cost'],f['clock'],f['clock_score']))
        self.last_banner=banner

    def confirm(self,f,slot):
        i=slot-1
        history=[r for r in self.samples if r[0]>self.used[i] and f['t']-r[0]<=1.55]
        for t,_,on,_,_,_,_ in reversed(history):
            if not on or f['t']-t>1.15:
                continue
            before=[r for r in history if -.65<=r[0]-t<=.05]
            badges=[r for r in before if r[1][i][0]>.86]
            repeat=any(r[1][i][1]>.72 for r in badges)
            selected=any(r[3]==slot for r in badges)
            if not badges or not (repeat or selected):
                continue
            values=[r[4] for r in history if abs(r[0]-t)<.28 and r[4] is not None]
            if len(values)>1 and max(values)-min(values)>.58:
                continue
            # End of targeting is more precise than a delayed EMPTY animation.
            press=[r for r in before if r[3]==slot]
            at=next((r for r in history if r[0]>press[-1][0]),None) if press else None
            if not at or abs(at[0]-t)>.24:
                at=min(history,key=lambda r:abs(r[0]-(t-.1)))
            self.used[i]=f['t']
            return dict(video_timestamp=at[0],game_remaining_time=at[5],game_time_score=at[6],
                        # A badge can outlive the activation. The projection joins
                        # meter readings by PTS, never by badge visibility.
                        cost_before=None,cost_after=at[4],skill_slot=slot,
                        state='CAST_CONFIRMED',estimated_skill_cost=0,review_required=False,
                        event_type='followup_activation' if repeat else 'zero_cost_cast',
                        detection_evidence=['zero_badge','banner_onset','rotation',
                            'repeat_counter' if repeat else 'selection_end'],
                        character_id=None,target=None,confidence_score=.84)
