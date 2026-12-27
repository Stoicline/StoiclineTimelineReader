"""Encounter identity is independent of event buffers and HUD gaps."""
from enum import StrEnum
from .evaluate import seconds


class Phase(StrEnum):
    PRE_BATTLE='PRE_BATTLE'
    ACTIVE='ACTIVE'
    TEMPORARILY_UNOBSERVABLE='TEMPORARILY_UNOBSERVABLE'
    END_CANDIDATE='END_CANDIDATE'
    FINISHED='FINISHED'


class Battle:
    def __init__(self):
        self.state=Phase.PRE_BATTLE
        self.clock=self.layout=self.gap=None
        self.dark=False
        self.reset=0

    def observe(self,f,a):
        t=f['t']
        now=seconds(f['clock'])
        box=f['boxes']['cards']
        layout=self.layout and max(abs(x-y) for x,y in zip(box,self.layout))<36
        meter=f['regions']['cost']['located']
        if not f['visible']:
            if self.state==Phase.ACTIVE:
                self.gap=t
                self.state=Phase.TEMPORARILY_UNOBSERVABLE
            if self.gap is not None:
                self.dark |= bool(a[::16,::16].mean()<12)
                if t-self.gap>=1.2 and (self.dark or not f['regions']['timer']['located']):
                    self.state=Phase.END_CANDIDATE
            return False
        rising=now is not None and self.clock is not None and now>self.clock+8
        self.reset=self.reset+1 if rising else 0
        opening=(now is not None and now>=179 and f['cost'] is not None and f['cost']<1)
        restart=False
        if self.state==Phase.END_CANDIDATE:
            # Black loading cut followed by a fresh full clock or new layout.
            restart |= self.dark and (opening or (now in (180,240) and now==self.clock)
                                      or (not layout and rising))
        if restart:
            self.state=Phase.FINISHED
            self.reset=0
        new=self.state in (Phase.PRE_BATTLE,Phase.FINISHED)
        if new or not rising and now is not None:
            self.clock=now
        if meter:
            self.layout=box
        self.dark=False
        self.gap=None
        self.state=Phase.ACTIVE
        return new
