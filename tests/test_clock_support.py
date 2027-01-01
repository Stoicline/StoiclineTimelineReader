import unittest
from stoiclinetimelinereader.chronology import timeline


def frames(texts):
    return [dict(t=i/10,visible=True,clock=None,clock_score=0,
                 clock_support={'text':text,'score':.87},
                 scene={'pause':False}) for i,text in enumerate(texts)]


class SupportedClock(unittest.TestCase):
    def test_confirm_shifted_integer(self):
        seq=frames(['02:05.300','02:05.200','02:05.100','02:05.000'])
        seq[-1].update(clock='05:00',clock_score=.94)
        point=list(timeline(seq,[0]))[-1]
        self.assertEqual(point['clock'],'02:05.000')
        self.assertEqual(point['rejected_clock'],'05:00')
        self.assertEqual(point['source'],'observed')

    def test_no_confirmation_across_pause_or_battle(self):
        seq=frames(['02:05.300','02:05.200','02:05.100','02:05.000'])
        self.assertFalse(any(x['clock'] for x in timeline(seq,[0,.2])))
        seq[2]['scene']['pause']=True
        self.assertFalse(any(x['clock'] for x in timeline(seq,[0])))

    def test_no_static_or_isolated_evidence(self):
        for texts in [['01:10.222']*8,['01:10.222','01:10.111','01:10.000']]:
            self.assertFalse(any(x['clock'] for x in timeline(frames(texts),[0])))

    def test_primary_decimal_survives(self):
        seq=frames(['02:05.300','02:05.200','02:05.100','02:05.000'])
        seq[2].update(clock='02:05.133',clock_score=.91)
        points=list(timeline(seq,[0]))
        self.assertEqual(points[2]['clock'],'02:05.133')
        self.assertEqual(len(points),4)

    def test_systematic_watermark_misread(self):
        seq=frames(['03:47.900','03:47.733','03:47.567','03:47.400','03:47.233'])
        for f in seq:
            f.update(clock='03:17',clock_score=.91)
        self.assertEqual([p['clock'] for p in timeline(seq,[0])],['03:17']*5)


class Budget(unittest.TestCase):
    def test_missing_optional_boss_has_interval(self):
        from stoiclinetimelinereader.hud import HUD
        from unittest.mock import patch
        import numpy as np
        hud=HUD()
        a=np.zeros((540,960,3),'uint8')
        with patch('stoiclinetimelinereader.hud.rail',return_value={'cost':[500,510,740,522],'cards':[500,425,740,506]}), \
             patch('stoiclinetimelinereader.hud.cost.read',return_value=5),patch('stoiclinetimelinereader.regions.boss',return_value=None) as boss:
            for t in [0,.1,.2,.3,.4]:
                hud.observe(a,t)
            self.assertEqual(boss.call_count,2)

    def test_split_rail_requires_central_text(self):
        import numpy as np
        from stoiclinetimelinereader.regions import split_rail
        a=np.zeros((540,960,3),'uint8')
        a[36:47,300:400]=(240,190,50)
        a[36:47,500:600]=(240,190,50)
        self.assertIsNone(split_rail(a))
        a[37:46,400:500:2]=220
        self.assertIsNotNone(split_rail(a))


class Alignment(unittest.TestCase):
    def test_refine_requires_digits_and_rechecks_cached_position(self):
        from unittest.mock import patch
        import numpy as np
        from stoiclinetimelinereader.clock_support import Support,ZERO
        gray=np.zeros((60,160),np.uint8)
        gray[13:26,34:43]=ZERO
        tracker=Support()
        f={}
        with patch('stoiclinetimelinereader.clock_support.read_candidate',return_value=('02:05.300',.9)):
            tracker.refine(gray,(29,10,110,29),f)
        self.assertEqual(f['clock_support']['text'],'02:05.300')
        blank={}
        tracker.refine(gray*0,(29,10,110,29),blank)
        self.assertNotIn('clock_support',blank)

    def test_no_decimal_consensus(self):
        from unittest.mock import patch
        from stoiclinetimelinereader.clock_support import verify_digits
        import numpy as np
        hit=dict(text='01:23.876',box=(4,4,86,23))
        with patch('stoiclinetimelinereader.clock_support.read_candidate',
                   side_effect=[('01:23.866',.90),('01:23.876',.91)]*5):
            verify_digits(np.zeros((30,100),np.uint8),hit)
        self.assertTrue(hit['seconds_only'])
        seq=frames(['01:24.066','01:23.966','01:23.876','01:23.766'])
        seq[2]['clock_support']=dict(hit,score=.90)
        self.assertEqual(list(timeline(seq,[0]))[2]['clock'],'01:23')
