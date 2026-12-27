import tempfile
import unittest
from pathlib import Path
import numpy as np
import cv2 as cv
from stoiclinetimelinereader import cost,raid
from stoiclinetimelinereader.detector import analyze
from stoiclinetimelinereader.debug import Debug
from stoiclinetimelinereader.evaluate import evaluate,match,labels
from stoiclinetimelinereader.state_machine import Machine
from .fixture import make


class Revision(unittest.TestCase):
    def test_occlusion(self):
        for read in (cost.read,raid.meter):
            self.assertIsNone(read(np.zeros((12,240,3),np.uint8)))

    def test_config_survives_gap(self):
        m=Machine(.5,.8)
        m.interrupt({'t':0})
        self.assertEqual((m.window,m.drop),(.5,.8))

    def test_match(self):
        def at(t):
            return dict(video_timestamp=t,battle_id=1,skill_slot=1)
        self.assertEqual(match([at(1),at(1.2)],[at(.8),at(1.01)],.3),[(0,0),(1,1)])
        self.assertEqual(match([at(1),at(1.2)],[at(1.15)],.3),[(1,0)])
        self.assertFalse(match([at(1)],[{**at(1),'battle_id':2}],.3))

    def test_no_labels(self):
        with self.assertRaises(ValueError):
            labels(Path(__file__).parents[1]/'configs/annotations.csv')

    def test_debug_metrics(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            make(p/'v.mp4',6,1280)
            out=p/'out'
            stats=analyze(p/'v.mp4',out,debug=Debug('event',1),burst_hz=20)
            self.assertGreater(stats['samples'],60)
            self.assertEqual(len(list((out/'debug').glob('*.jpg'))),5)
            raw=next((out/'debug').glob('*raw.jpg'))
            self.assertEqual(cv.imread(str(raw)).shape[:2],(720,1280))
            csv=p/'labels.csv'
            csv.write_text((Path(__file__).parents[1]/'configs/annotations.csv').read_text()+
                '1,2,3:58,1,8,5,3,cast,fixture\n1,4,3:56,2,7,5,2,cast,fixture\n1,0,,,6,,,sample,fixture\n')
            self.assertNotIn('confirmed_only',evaluate(out))
            report=evaluate(out,csv)
            self.assertEqual(report['confirmed_only']['tp'],2)
            self.assertEqual(report['cost_bar_n'],1)
