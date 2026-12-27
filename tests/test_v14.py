import unittest
import numpy as np
from stoiclinetimelinereader.segments import boundaries
from stoiclinetimelinereader.native_clock import digits
from stoiclinetimelinereader.offline import corroborate


def sample(t,visible=True,clock=None,pause=False,result=False):
    return dict(t=t,clock=clock,cost=.4,visible=visible,scene=dict(
        black=False,pause=pause,side=40,red_title=.1 if result else 0.))


class Offline(unittest.TestCase):
    def test_no_clock_restart(self):
        data=[sample(0),sample(1,False,pause=True)]
        data.extend(sample(t,False,result=True) for t in (3,3.1,3.2))
        starts,_=boundaries(data+[sample(5)])
        self.assertEqual(starts,[0,5])

    def test_long_pause(self):
        starts,_=boundaries([sample(0),sample(1,False,pause=True),sample(21)])
        self.assertEqual(starts,[0])

    def test_reject_clock_glitch(self):
        data=[sample(t,clock='1:20') for t in range(4)]
        data.extend([sample(4,clock='3:59'),sample(5,clock='1:19')])
        self.assertEqual(boundaries(data)[0],[0])

    def test_clock_reset_is_only_a_candidate(self):
        data=[sample(t,clock='1:20' if t<4 else '3:59') for t in range(8)]
        self.assertEqual(boundaries(data)[0],[0])
        self.assertFalse(boundaries(data)[1][0]["confirmed"])

    def test_no_clock_on_flat(self):
        self.assertIsNone(digits(np.zeros((16,41),np.uint8)))

    def test_gray_no_cast(self):
        e=dict(skill_slot=1,state='UNCERTAIN',video_timestamp=2,
               detection_evidence=['selection_end','drop','persistent'])
        rows=[dict(sample(t),selected=None,cards=['gray']*3) for t in (1.9,2,2.1)]
        corroborate(e,rows)
        self.assertEqual(e['state'],'UNCERTAIN')
