import unittest
import numpy as np
import cv2 as cv
from stoiclinetimelinereader.geometry import Mapping,Viewport,local_box,inside
from stoiclinetimelinereader.hud import HUD
from .fixture import scene


class Coordinates(unittest.TestCase):
    def test_known(self):
        m=Mapping((1280,640),(960,480),(0,24,960,456))
        self.assertEqual(m.point((640,320),'raw','canvas'),(480,270))
        self.assertEqual(m.point((0,54),'evidence','raw'),(0,32))
        self.assertEqual(m.point((0,0),'content','raw'),(0,32))
        self.assertEqual(local_box((40,70),(1,2,4,10),2),[42,74,48,90])
        self.assertFalse(inside([1,2,967,542]))

    def test_roundtrip(self):
        for m in (Mapping((1919,1079),(960,540),(9,21,957,502)),Mapping((848,480),(848,480),(0,0,848,480))):
            for s in ('raw','decoded','content','canvas','evidence'):
                for target in ('raw','decoded','content','canvas','evidence'):
                    r=[3,2,123,200]
                    np.testing.assert_allclose(m.box(m.box(r,s,target),target,s),r)

    def test_border_history(self):
        a=cv.copyMakeBorder(scene(1),30,30,60,60,0)
        a[3:14,300:370]=255
        v=Viewport()
        for _ in range(4):
            _,m=v.project(a)
        self.assertEqual(m.content,(60,30,1020,570))
        self.assertEqual(v.project(np.zeros_like(a))[1].content,m.content)

    def test_missing_timer(self):
        a=scene(1)
        a[:120]=0
        f,_=HUD().observe(a)
        self.assertTrue(f['visible'])
        self.assertIsNone(f['clock'])
        self.assertTrue(f['regions']['cards']['located'])

    def test_region_expiration(self):
        h=HUD()
        h.observe(scene(1),0)
        blank=np.zeros_like(scene(1))
        for t,status in ((.1,'occluded'),(.8,'expired')):
            f,_=h.observe(blank,t)
            self.assertFalse(f['visible'])
            self.assertIsNone(f['cost'])
            self.assertEqual(f['regions']['cards']['status'],status)
            self.assertEqual(f['regions']['cards']['last_reliable'],0)

    def test_hand_continuity(self):
        from stoiclinetimelinereader.cards import fingerprint,same_hand
        a=np.random.default_rng(1).integers(0,255,(80,228,3),dtype=np.uint8)
        before=fingerprint(a)
        a[:,:76]=0
        self.assertTrue(same_hand(before,fingerprint(a)))
        a[:,76:152]=0
        self.assertFalse(same_hand(before,fingerprint(a)))

    def test_review_without_debit(self):
        from stoiclinetimelinereader.state_machine import Machine
        m=Machine()
        for i,(slot,rotations,state) in enumerate(((3,[],'selected'),(None,[3],'empty'),(None,[],'gray'))):
            m.step(dict(t=i/10,clock=None,clock_score=0,cost=None,selected=slot,
                        rotations=rotations,cards=['gray','gray',state]))
        e,=m.settle(2)
        self.assertEqual(e['state'],'UNCERTAIN')
        self.assertIn('refill',e['detection_evidence'])
        self.assertIsNone(e['estimated_skill_cost'])

    def test_rapid_successive_debits(self):
        from stoiclinetimelinereader.state_machine import Machine
        m=Machine()
        events=[]
        for i,(c,r) in enumerate(((7.42,[]),(3.54,[]),(.58,[1]),(.62,[2]))):
            events.extend(m.step(dict(t=i/10,clock=None,clock_score=0,cost=c,
                                      selected=None,rotations=r)))
        self.assertEqual([(e['skill_slot'],e['video_timestamp']) for e in events],[(1,.1),(2,.2)])
        self.assertTrue(all(e['state']=='CAST_CONFIRMED' for e in events))
