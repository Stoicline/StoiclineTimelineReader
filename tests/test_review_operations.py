import unittest
import numpy as np
from stoiclinetimelinereader.operation import resolve_switches,assess_rotation
from stoiclinetimelinereader.cards import empty_detail
from stoiclinetimelinereader.raid import EMPTY
import cv2 as cv


class Switches(unittest.TestCase):
    def setUp(self):
        hand=np.random.default_rng(0).integers(0,240,(80,228),dtype=np.uint8)
        self.ctx=dict(frames=[(t,[True,False,False] if t<1 else [False,True,False],hand.copy())
                              for t in [.9,.95,1.,1.05,1.1,1.15,1.2,1.25,1.3]],
                      costs=[(t,5) for t in [.9,.95,1.,1.05,1.1,1.15]],drops=[1.2],rotations=[(1.3,2)])
        self.e=dict(video_timestamp=1,battle_id=1,state='UNCERTAIN',operation_state='SWITCHED',
                    skill_slot=1,detection_evidence=['deselected'],review_required=True)
        self.cast=dict(video_timestamp=1.2,battle_id=1,state='CAST_CONFIRMED',skill_slot=2,
                       detection_evidence=['target_strip','persistent','icon_exit','drop'])
        self.events=[self.e,self.cast]

    def test_retained_switch(self):
        record={}
        resolve_switches(self.events,self.ctx,record)
        self.assertEqual(self.e['state'],'CANCELLED')
        self.assertFalse(self.e['review_required'])
        self.assertEqual(record['switches'][0]['original']['state'],'UNCERTAIN')
        self.assertEqual(self.cast['state'],'CAST_CONFIRMED')

    def test_second_debit_is_not_cancellation(self):
        self.ctx['drops'].insert(0,1.)
        resolve_switches(self.events,self.ctx,{})
        self.assertEqual(self.e['state'],'UNCERTAIN')

    def test_obscured_payment_or_portrait(self):
        self.ctx['costs']=[(1.05,5),(1.1,5),(1.15,5)]
        resolve_switches(self.events,self.ctx,{})
        self.assertEqual(self.e['state'],'UNCERTAIN')
        self.ctx['costs'][:0]=[(.9,5),(.95,5),(1.,5)]
        for t,_,a in self.ctx['frames']:
            if t>1.2:
                a[:,:76]=80
        resolve_switches(self.events,self.ctx,{})
        self.assertEqual(self.e['state'],'UNCERTAIN')

    def test_lettering(self):
        template=EMPTY[10:36,1:54]
        def details(a):
            return empty_detail(a,template,cv.matchTemplate(a,template,cv.TM_CCOEFF_NORMED))
        self.assertGreater(details(template)['strokes'],.99)
        panel=np.full_like(template,170)
        panel[12:]=210
        self.assertEqual(details(panel)['strokes'],0)
        e=dict(state='UNCERTAIN',detection_evidence=['rotation'],review_required=True)
        assess_rotation(e,details(panel))
        self.assertTrue(e['review_required'])
        self.assertEqual(e['operation_state'],'OCCLUDED')


class InterruptedSelection(unittest.TestCase):
    def test_interrupt_may_follow_debit_but_not_icon_exit(self):
        from unittest.mock import Mock
        from stoiclinetimelinereader.resweep import recover_interrupted
        for t,expected in [(1.07,'CAST_CONFIRMED'),(1.2,'UNCERTAIN')]:
            e=dict(video_timestamp=t,skill_slot=2,battle_id=1,state='UNCERTAIN',
                   screenshot_paths=[],detection_evidence=['selection_interrupted'])
            hit=dict(video_timestamp=1.,skill_slot=2,card_change_timestamp=1.13,
                     state='CAST_CONFIRMED',detection_evidence=['drop','target_strip','persistent','icon_exit'])
            events=[e]
            recover_interrupted(events,[hit],{},Mock(),[0])
            self.assertEqual(len(events),1)
            self.assertEqual(events[0]['state'],expected)


class FaintEmpty(unittest.TestCase):
    def cycle(self):
        rng=np.random.default_rng(9)
        card,empty,new=rng.uniform(20,200,(3,12,16)).astype('float32')
        return [(.85,(.2,8,16,card)),(.92,(.2,8,16,card)),
                (1.12,(.43,13,16,empty)),(1.16,(.40,12,16,empty)),(1.20,(.39,13,17,empty)),
                (1.36,(.24,14,18,new)),(1.41,(.2,15,18,new))]

    def test_stable_strokes_and_refill(self):
        from stoiclinetimelinereader.cards import faint_cycle
        result=faint_cycle(self.cycle(),1)
        self.assertEqual((result['support'],result['refill']),(3,1.41))

    def test_no_refill_or_moving_edges(self):
        from stoiclinetimelinereader.cards import faint_cycle
        samples=self.cycle()
        self.assertIsNone(faint_cycle(samples[:-1],1))
        samples[3]=(1.16,(.41,24,16,samples[3][1][3]))
        self.assertIsNone(faint_cycle(samples,1))

    def test_gray_retained_portrait_not_empty(self):
        from stoiclinetimelinereader.cards import faint_cycle
        samples=self.cycle()
        for i in range(2,5):
            samples[i]=(samples[i][0],(.44,13,16,samples[0][1][3]*.35))
        self.assertIsNone(faint_cycle(samples,1))

    def test_horizontal_panel_not_lettering(self):
        from stoiclinetimelinereader.cards import letter_sample,letter_filters
        panel=np.full((62,88),120,np.uint8)
        panel[21:]=200
        self.assertLess(letter_sample(panel,list(letter_filters()))[0],.36)
