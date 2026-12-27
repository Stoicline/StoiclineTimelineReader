import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
import online
from stoiclinetimelinereader.axis import project
from stoiclinetimelinereader.prices import before
from stoiclinetimelinereader.rail_slots import measure

class Reader(unittest.TestCase):
    def test_feedback_time_and_fee(self):
        with tempfile.TemporaryDirectory() as tmp:
            e=dict(video_timestamp=1.25,game_remaining_time='02:12.622',time_source='inferred',
                   skill_slot=2,event_id=2,battle_id=1,state='CAST_CONFIRMED',cost_before=4.1,cost_after=1.1)
            project(Path(tmp),[e],{})
            self.assertEqual(e['axis_time'],'02:12')
            self.assertTrue(e['cost_review_required'])
            e.update(cost_source='manually_corrected',estimated_actual_cost=3)
            project(Path(tmp),[e],{})
            self.assertEqual(e['skill_cost'],3)

    def test_price_lifecycle(self):
        rows=[(.8,1,[3,0,2],[]),(.9,1,[3,0,1],[])]
        self.assertEqual(before(rows,1,1,2,0),0)
        self.assertIsNone(before(rows,1,1,3,0))
        self.assertIsNone(before(rows,1,1,1,.85))
        self.assertEqual(before(rows,1,1,1,0),3)
        rows.append((.98,1,[1,2,3],[1]))
        self.assertIsNone(before(rows,1,1,1,0))

    def test_capacity(self):
        for n in (9,10,10.5,11,12):
            a=np.zeros((12,300,3),np.uint8)
            for x in range(0,int(n*20),20):
                a[:,x:min(x+18,int(n*20))]=(240,170,30)
            rail=measure(a,(0,0,200,12))
            self.assertEqual(rail['capacity'],n)
            self.assertEqual(rail['fill'],n)

    def test_links(self):
        self.assertTrue(online.normalize('BV1234567890').startswith('https://www.bilibili.com/'))
        self.assertEqual(online.normalize('b23.tv/abc'),'https://b23.tv/abc')
        for u in ('file:///tmp/video.mp4','https://127.0.0.1/t.mp4','https://example.org/test'):
            with self.assertRaises(ValueError):online.normalize(u)

    def test_download_cancel(self):
        def stop(opts):
            opts['progress_hooks'][0]({})
        with patch('yt_dlp.YoutubeDL',side_effect=stop),self.assertRaises(InterruptedError):
            online.download(dict(format='1'),Path('.'),dict(cancel=True))
