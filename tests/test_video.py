import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import cv2 as cv
import numpy as np
from stoiclinetimelinereader import timer, cost
from stoiclinetimelinereader.hud import HUD,normalize,crop,DEFAULT,config
from stoiclinetimelinereader.cards import Cards
from stoiclinetimelinereader.video import Video,extract
from stoiclinetimelinereader.detector import analyze
from .fixture import scene,make

cv.setNumThreads(1)


class Vision(unittest.TestCase):
    def test_resolution_and_border(self):
        for w in (640,960,1280,1920):
            a=cv.resize(scene(0,7),(w,w*9//16))
            f,_=HUD().observe(normalize(cv.copyMakeBorder(a,40,40,16,16,0)))
            self.assertTrue(f['visible'])
            self.assertAlmostEqual(f['cost'],7,delta=.25)

    def test_pause_speed(self):
        for sec in (120,120,119,116,114,114,109):
            self.assertEqual(timer.read(crop(scene(0,clock=sec),DEFAULT['timer']))[0],
                             '%d:%02d'%divmod(sec,60))

    def test_cover(self):
        hud=HUD()
        self.assertTrue(hud.observe(scene(0))[0]['visible'])
        self.assertFalse(hud.observe(np.zeros_like(scene(0)))[0]['visible'])
        self.assertTrue(hud.observe(scene(1))[0]['visible'])

    def test_cards(self):
        c=Cards()
        def read(**kw):
            return c.observe(crop(scene(0,**kw),DEFAULT['cards']))
        read()
        self.assertEqual(read(chosen=1)[2],2)
        self.assertFalse(read()[1])
        read(cards=[0,1,0])
        self.assertEqual(read(cards=[0,1,0])[1],[2])

    def test_bar(self):
        for n in (0,1,2.5,6,9.7,10):
            self.assertAlmostEqual(cost.read(crop(scene(0,n),DEFAULT['cost'])),n,delta=.1)


class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.root=Path(cls.tmp.name)
        cls.src=cls.root/'vfr.mp4'
        make(cls.src,vfr=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_vfr_range(self):
        with Video(self.src) as v:
            times=[t for t,_ in v.frames(2,2.2,30)]
        np.testing.assert_allclose(times,[2,2+2/30,2.1,2+4/30,2+5/30],atol=1e-6)
        out=self.root/'hd.jpg'
        self.assertAlmostEqual(extract(self.src,2.01,out),2+2/30,places=5)
        self.assertEqual(cv.imread(str(out)).shape[:2],(540,960))

    def test_json_limits_cleanup(self):
        root=self.root/'out'
        stats=analyze(self.src,root,limit=2)
        es=json.loads((root/'events.json').read_text())
        self.assertEqual(stats['confirmed'],2,es)
        self.assertEqual([e['skill_slot'] for e in es],[1,2])
        self.assertEqual(set(root.iterdir()),{root/x for x in
                        ['evidence','logs','events.json','summary.json','axis.md','axis.csv']})
        self.assertEqual(stats['output_bytes'],sum(p.stat().st_size for p in root.rglob('*') if p.is_file()))
        self.assertLessEqual(len(list(root.rglob('*.jpg'))),2)
        for e in es:
            self.assertIsNone(e['target'])
            self.assertTrue(all((root/p).is_file() for p in e['screenshot_paths']))
        self.assertTrue(self.src.is_file())

    def test_exception_close(self):
        with patch('stoiclinetimelinereader.video.av.open') as op:
            s=op.return_value.streams.video[0]
            s.duration=None
            op.return_value.duration=None
            with self.assertRaises(RuntimeError):
                with Video(self.src):
                    raise RuntimeError('interrupted')
            op.return_value.close.assert_called_once()

    def test_two_battles(self):
        frames=[(i/10,scene(0) if i<4 or i>=20 else np.zeros_like(scene(0))) for i in range(24)]
        with patch.object(Video,'frames',return_value=iter(frames)):
            stats=analyze(self.src,self.root/'multi',mb=0)
        self.assertEqual(stats['battles'],2)
        self.assertEqual(stats['screenshots'],0)

    def test_containers(self):
        for ext in ('mkv','mov'):
            path=self.root/('small.'+ext)
            make(path,1)
            with Video(path) as v:
                self.assertEqual(v.info['codec'],'h264')
                self.assertEqual(len(list(v.frames())),10)

    def test_shift_and_manual(self):
        a=scene(0)
        a[390:]=np.roll(a[390:],-65,axis=1)
        f,_=HUD().observe(a)
        self.assertEqual(f['source'],'rail')
        self.assertAlmostEqual(f['boxes']['cost'][0],575,delta=2)
        p=self.root/'manual.json'
        p.write_text(json.dumps(f['boxes']))
        self.assertAlmostEqual(HUD(config(p)).observe(a)[0]['cost'],6,delta=.1)

    def test_short_cover(self):
        frames=[(0.,scene(0)),(.1,np.zeros_like(scene(0))),(.2,scene(0,2))]
        with patch.object(Video,'frames',return_value=iter(frames)):
            stats=analyze(self.src,self.root/'gap')
        self.assertEqual(stats['uncertain'],1)
        self.assertEqual(stats['confirmed'],0)
        self.assertEqual(stats['battles'],1)

    def test_digit_fallback(self):
        a=np.zeros((40,45,3),np.uint8)
        cv.putText(a,'7',(4,32),0,1,(255,255,255),2,cv.LINE_AA)
        self.assertEqual(cost.numeral(a),7)

    def test_calibration_roundtrip(self):
        from stoiclinetimelinereader.hud import calibrate
        rects=[(x,y,r-x,b-y) for x,y,r,b in DEFAULT.values()]
        path=self.root/'new.json'
        with patch.object(cv,'selectROI',side_effect=rects), patch.object(cv,'destroyWindow'), patch.object(cv,'destroyAllWindows'):
            calibrate(scene(0),path)
        self.assertEqual(config(path),DEFAULT)
