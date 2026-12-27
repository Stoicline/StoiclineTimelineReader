import unittest
import numpy as np
from stoiclinetimelinereader import signed
from stoiclinetimelinereader.battle import Battle,Phase
from stoiclinetimelinereader.lifecycle import Slot
from stoiclinetimelinereader.activation import Activations
from stoiclinetimelinereader.state_machine import Machine


class Regression(unittest.TestCase):
    def test_signed(self):
        a=np.zeros((12,240,3),np.uint8)
        self.assertIsNone(signed.read(a,None,1)['bar'])
        a[:,:62]=(0,155,252)
        self.assertAlmostEqual(signed.read(a,-3,1)['bar'],-2.5,delta=1/24)
        self.assertTrue(signed.read(a,2,1)['conflict'])
        a[:,:62]=(250,170,0)
        self.assertAlmostEqual(signed.read(a,2,1)['bar'],2.5,delta=1/24)

    def test_slot_cancellation_and_gray(self):
        s=Slot()
        for t,raw in enumerate(('normal','selected','gray','gray','obscured')):
            self.assertFalse(s.observe(t/10,raw,0,False))
            if t==2:self.assertEqual(s.state,'CANCELLED')
        self.assertEqual(s.state,'OCCLUDED')

    def test_continuity_and_reset(self):
        battle=Battle()
        def frame(t,clock):
            f=dict(t=t,clock=clock,visible=bool(clock),cost=3,boxes=dict(cards=[1,2,3,4]),
                   regions=dict(timer=dict(located=bool(clock)),cost=dict(located=bool(clock))))
            return battle.observe(f,np.zeros((54,96,3)))
        self.assertTrue(frame(0,'2:22'))
        frame(.2,None)
        self.assertEqual(battle.state,Phase.TEMPORARILY_UNOBSERVABLE)
        frame(4,None)
        self.assertEqual(battle.state,Phase.END_CANDIDATE)
        self.assertFalse(frame(7,'2:21'))
        self.assertFalse(frame(7.2,'4:00'))
        self.assertFalse(frame(7.4,'3:59'))

    def test_independent_zero_signals(self):
        for counter,banner,expected in [(0,True,False),(.91,False,False),(.91,True,True)]:
            m=Activations()
            for t in (0,.1,.2):
                f=dict(t=t,selected=None,cost=-2.,clock=None,clock_score=0.,
                       markers=([(.95,counter),(0,0),(0,0)],t==.1 and banner))
                m.observe(f)
            self.assertEqual(bool(m.confirm(f,1)),expected)
            self.assertIsNone(m.confirm(f,1))
            self.assertIsNone(m.confirm(f,2))

    def test_cross_zero_same_slot(self):
        m=Machine()
        out=[]
        for i,(c,r) in enumerate(((3.9,[]),(.9,[]),(.95,[1]),(1.,[]),(-4.9,[]),(-4.85,[1]))):
            out+=m.step(dict(t=i/10,clock=None,clock_score=0,selected=None,rotations=r,cost=c))
        self.assertEqual([e['estimated_skill_cost'] for e in out],[3.,5.9])
        self.assertEqual([e['event_type'] for e in out],['paid_cast']*2)
