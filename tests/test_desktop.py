from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile
import av
import review
import revisions
import feedback
from tests.fixture import make


class Desktop(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.base=Path(d.name)
        self.key='run-123'
        self.root=self.base/self.key/'result'
        self.root.mkdir(parents=True)
        self.movie=self.base/'中文 影视.mp4'
        event=dict(event_id=1,video_timestamp=.4,battle_id=1,skill_slot=None,state='UNCERTAIN',
                   time_source='unknown',game_remaining_time=None,review_required=True,
                   detection_evidence=['drop'],screenshot_paths=[])
        (self.root/'events.json').write_text(json.dumps([event]))
        (self.root/'summary.json').write_text(json.dumps(dict(battles=1,video=dict(duration=2))))
        (self.root.parent/'analysis.log').write_text('private /Users/secret/path\n视频 0.00 / 2 秒 · 事件 0\n',encoding='utf8')

    def edit(self,version,**args):
        return revisions.view(self.root,self.base,self.key,dict(version=version,**args))

    def test_feedback_private_and_replay(self):
        self.edit(0,id=1,state='REJECTED',skill_slot=3,notes='secret /Users/secret')
        self.edit(1,video_timestamp=.6,state='CAST_CONFIRMED',battle_id=1,skill_slot=2,actual=0)
        dst=self.base/'feedback.zip'
        feedback.bundle(self.root,self.base,self.key,self.movie,dst)
        with ZipFile(dst) as z:
            self.assertIsNone(z.testzip())
            self.assertNotIn('clip.mp4',z.namelist())
            for name in z.namelist():
                self.assertNotIn(b'secret',z.read(name))
                self.assertNotIn(str(self.base).encode(),z.read(name))
            self.assertEqual([c['operation'] for c in json.loads(z.read('changes.json'))],['edit','add'])
            self.assertEqual(json.loads(z.read('predictions.json'))[0]['state'],'UNCERTAIN')
            self.assertEqual(json.loads(z.read('reviewed.json'))[0]['state'],'REJECTED')
            self.assertEqual(json.loads(z.read('reviewed.json'))[1]['estimated_actual_cost'],0)
            self.assertEqual(len(json.loads(z.read('progress.json'))),1)

    def test_clip_only_on_request(self):
        make(self.movie,seconds=1)
        dst=self.base/'feedback.zip'
        feedback.bundle(self.root,self.base,self.key,self.movie,dst,1)
        with ZipFile(dst) as z:
            import io
            with av.open(io.BytesIO(z.read('clip.mp4'))) as movie:
                self.assertFalse(movie.streams.audio)
                self.assertGreater(sum(1 for f in movie.decode(video=0)),5)

    def test_timestamp_undo_and_bounds(self):
        with self.assertRaises(ValueError):
            self.edit(0,id=1,state='CAST_CONFIRMED',video_timestamp=50)
        data=self.edit(0,id=1,state='CAST_CONFIRMED',video_timestamp=1.1,clock='00:07.3',skill_slot=1)
        self.assertEqual(data['events'][0]['activation_timestamp'],1.1)
        self.assertEqual(self.edit(1,undo=True)['events'][0]['video_timestamp'],.4)

    def test_cleanup_scope(self):
        with patch.object(review,'DATA',self.base):
            partial=self.root.parent/'partial'
            partial.mkdir()
            review.clean_cache()
            self.assertFalse(partial.exists())
            self.assertTrue((self.root/'events.json').exists())

    def test_direct_exports_keep_prior_files(self):
        (self.root.parent/'input.json').write_text(json.dumps(dict(video=str(self.movie))))
        with patch.object(review,'window',object()),patch.object(review,'DATA',self.base),patch.object(Path,'home',return_value=self.base):
            self.edit(0,id=1,state='CAST_CONFIRMED',video_timestamp=1.1,clock='00:07.3',skill_slot=1)
            for name in ('feedback.zip','axis.csv','axis.md','events.json','summary.json','original-events.json','feedback.zip'):
                path=Path(review.save_file(self.key,name).removeprefix('已导出 '))
                self.assertGreater(path.stat().st_size,0)
            self.assertEqual(len(list(path.parent.glob('*feedback.zip'))),2)
            with ZipFile(path) as z:
                self.assertEqual(json.loads(z.read('reviewed.json'))[0]['video_timestamp'],1.1)
