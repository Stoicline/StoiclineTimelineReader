"""One short-lived visual operation history per hand position."""
class Slot:
    def __init__(self):
        self.selected=None
        self.exit=None
        self.empty=None
        self.transitions=0
        self.state='UNKNOWN'

    def observe(self,t,raw,delta,rotation):
        consumed=False
        if raw=='obscured':
            self.state='OCCLUDED'
        elif raw=='selected':
            self.state='TARGETING' if self.selected is not None else 'SELECTED'
            self.selected=t
            self.exit=None
            self.transitions=0
        else:
            if self.selected is not None:
                if t-self.selected<=.35:
                    self.exit=t
                self.selected=None
            if self.exit is not None and t-self.exit>.75:
                self.exit=None
            if rotation or raw=='empty':
                self.empty=t
                self.exit=None
                self.state='EMPTY'
            elif self.empty is not None and t-self.empty<.45 and raw=='transition':
                self.state='REFILLING'
            elif self.exit is not None and raw=='transition':
                self.transitions+=1
                self.state='CONSUMED' if self.transitions>=2 else 'UNKNOWN'
            elif self.exit is not None:
                consumed=self.transitions>=2 and delta is not None and delta<.32
                self.state='REFILLING' if consumed else 'CANCELLED'
                self.exit=None
            else:
                self.state={'normal':'READY','gray':'UNAVAILABLE','rotated':'REFILLING'}.get(raw,'UNKNOWN')
        return consumed


class Hand:
    def __init__(self):
        self.slots=[Slot() for _ in range(3)]

    def update(self,f):
        f['refills']=[]
        for i,slot in enumerate(self.slots):
            if slot.observe(f['t'],f['cards'][i],f['changes'][i],i+1 in f['rotations']):
                f['refills'].append(i+1)
        f['lifecycle']=[s.state for s in self.slots]
