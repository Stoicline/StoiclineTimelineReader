import unittest
import numpy as np
from stoiclinetimelinereader.geometry import Viewport, bounds
from stoiclinetimelinereader.prices import read, BANK, IDS
from stoiclinetimelinereader.rail_slots import consensus, measure


class PaddedLayout(unittest.TestCase):
    def test_colour_margins(self):
        for w in (640,960,1280,1920):
            h=w*9//20
            frame=np.full((h,w,3),40,np.uint8)
            frame[:,w//5:-w//5]=np.random.default_rng(8).integers(
                80,240,(h,3*w//5,3),dtype=np.uint8)
            v=Viewport()
            for _ in range(3):
                _,m=v.project(frame)
            self.assertLessEqual(abs(m.content[0]-w//5),1)
            self.assertLessEqual(abs(m.content[2]-4*w//5),1)
            self.assertEqual(v.project(np.zeros_like(frame))[1].content,m.content)
            frame[:,:w//5]=frame[:,w//5:2*w//5]
            self.assertEqual(bounds(frame),(0,0,w,h))

    def test_lifted_badge(self):
        a=np.zeros((118,201,3),np.uint8)
        a[4:22,75:89]=BANK[0,:,:,None]
        self.assertEqual(read(a,(0,46,201,118)),[None,int(IDS[0]),None])

    def test_faint_empty_dividers(self):
        a=np.zeros((12,260,3),np.uint8)
        a[:,:180]=(88,60,40)
        a[:,:42]=(245,170,0)
        for i in (18,36,72,90,108,144,162):
            a[:,i]=(75,50,30)
        rail=measure(a,(0,0,168,12))
        self.assertEqual(rail['capacity'],10)
        self.assertIsNone(rail['fill'])

    def test_capacity_is_local(self):
        votes=[(i,1,11.5) for i in (1,2,3)]
        self.assertEqual(consensus(votes,8,1),11.5)
        self.assertIsNone(consensus(votes,8,2))
        self.assertIsNone(consensus(votes,18,1))
        self.assertIsNone(consensus(votes+[(8,1,10)],8,1))

    def test_leading_offset(self):
        from stoiclinetimelinereader.signed import offset_read
        rail=np.zeros((12,240,3),np.uint8)
        rail[:,3:53]=(240,180,35)
        result=offset_read(rail,2,1)
        self.assertAlmostEqual(result['bar'],2,delta=.05)
        self.assertEqual(result['offset_pixels'],3)
        self.assertIsNone(offset_read(rail,4,1))
        self.assertIsNone(offset_read(rail,-1,1))
        rail[:,:18]=0
        self.assertIsNone(offset_read(rail,None,1))

    def test_animation_and_layout_change(self):
        v=Viewport()
        frame=np.full((360,800,3),40,np.uint8)
        rng=np.random.default_rng(2)
        frame[:,160:640]=rng.integers(90,240,(360,480,3),dtype=np.uint8)
        for _ in range(4):
            _,mapping=v.project(frame)
        self.assertAlmostEqual(mapping.content[0],160,delta=1)
        frame[:230,160:640]=40
        self.assertEqual(bounds(frame),(0,0,800,360))
        for _ in range(10):
            self.assertEqual(v.project(frame)[1].content,mapping.content)
        frame[:]=rng.integers(40,240,frame.shape,dtype=np.uint8)
        for _ in range(4):
            _,mapping=v.project(frame)
        self.assertEqual(mapping.content,(0,0,800,360))
