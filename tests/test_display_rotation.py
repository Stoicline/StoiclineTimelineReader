import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import av
import cv2 as cv
import numpy as np

from stoiclinetimelinereader.video import Video, extract, oriented


class DisplayRotation(unittest.TestCase):
    def test_luma_coordinates(self):
        luma=np.arange(12).reshape(3,4)
        for angle,index in [(0,0),(90,3),(-90,8),(180,11)]:
            view=oriented(luma,SimpleNamespace(rotation=angle))
            self.assertTrue(np.shares_memory(view,luma))
            self.assertEqual(view[0,0],index)

    @unittest.skipUnless(hasattr(av.video.stream.VideoStream,'set_display_rotation'),
                         'PyAV cannot write display matrices')
    def test_portrait_storage_landscape_playback(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'横屏 录制.mp4'
            a=np.zeros((1200,540,3),np.uint8)
            a[:300,400:]=255
            with av.open(str(path),'w') as dst:
                stream=dst.add_stream('mpeg4',rate=25)
                stream.width,stream.height=540,1200
                stream.pix_fmt='yuv420p'
                stream.set_display_rotation(90)
                for packet in stream.encode(av.VideoFrame.from_ndarray(a,format='bgr24')):
                    dst.mux(packet)
                for packet in stream.encode():
                    dst.mux(packet)
            with Video(path) as video:
                t,frame=next(video.frames())
                self.assertEqual(t,0)
                self.assertEqual(frame.shape[:2],(432,960))
                self.assertGreater(frame[30,30].mean(),230)
                self.assertEqual((video.info['width'],video.info['height']),(1200,540))
            dest=Path(tmp)/'still.jpg'
            extract(path,0,dest)
            still=cv.imdecode(np.frombuffer(dest.read_bytes(),np.uint8),1)
            self.assertEqual(still.shape[:2],(540,1200))
            self.assertGreater(still[30,30].mean(),230)
