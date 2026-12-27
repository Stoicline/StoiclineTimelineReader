import json
from pathlib import Path
import tempfile
import unittest

import revisions


class HumanProjection(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data=Path(temp.name)
        self.root=self.data/'result'
        self.root.mkdir()
        self.raw=dict(event_id=1,battle_id=1,state='CAST_CONFIRMED',video_timestamp=1.,
                      cost_before_timestamp=.90,cost_before=7.,cost_after=2.,skill_slot=2,
                      time_source='unknown',game_remaining_time=None,review_required=False,
                      detection_evidence=['persistent','drop'],screenshot_paths=[])
        (self.root/'summary.json').write_text(json.dumps(dict(video=dict(duration=5),battles=1)))
        self.save()

    def save(self):
        (self.root/'events.json').write_text(json.dumps([self.raw]))

    def edit(self,**kw):
        return revisions.view(self.root,self.data,'test',dict(version=0,state='CAST_CONFIRMED',**kw))

    def test_manual_cast_inside_drop_is_not_free_by_default(self):
        out=self.edit(battle_id=1,video_timestamp=.94,skill_slot=1)
        cast=next(e for e in out['events'] if e['event_id']==1)
        self.assertEqual(cast['observed_net_drop'],5)
        self.assertIsNone(cast['estimated_actual_cost'])
        self.assertTrue(cast['shared_debit'])
        restored=revisions.view(self.root,self.data,'test',dict(version=1,undo=True))
        self.assertEqual(restored['events'][0]['estimated_actual_cost'],5)

    def test_manual_zero_does_not_claim_the_debit(self):
        out=self.edit(battle_id=1,video_timestamp=.94,skill_slot=1,actual=0)
        self.assertEqual(next(e for e in out['events'] if e['event_id']==1)['estimated_actual_cost'],5)

    def test_badge_cannot_follow_a_slot_correction(self):
        self.raw.update(cost_after=7.,detection_evidence=['zero_badge','banner_onset'])
        self.save()
        e=self.edit(id=1,skill_slot=3)['events'][0]
        self.assertIsNone(e['displayed_skill_cost'])
        self.assertIsNone(e['estimated_actual_cost'])
        self.assertEqual(e['initial_prediction']['skill_slot'],2)
        self.assertEqual(json.loads((self.root/'events.json').read_text()),[self.raw])

    def test_export_tracks_human_anchor(self):
        self.edit(id=1,skill_slot=3,actual=2,clock='01:40.9')
        s=json.loads(revisions.download(self.root,self.data,'test','summary.json'))
        self.assertEqual(s['axis_clock_sources']['manually_corrected'],1)
        self.assertEqual(s['axis_cost_sources']['manually_corrected'],1)

    def test_repeat_net_uses_chronological_pair(self):
        from stoiclinetimelinereader.axis import project
        logs=self.root/'logs'
        logs.mkdir()
        observations=[(.9,-3.99),(1.,-3.91),(1.1,-3.86)]
        for paused in (False,True):
            rows=[dict(t=t,visible=True,scene=dict(pause=paused and t<1),cost=v) for t,v in observations]
            (logs/'trace.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rows))
            (logs/'clock.jsonl').write_text('{"source":"unknown"}\n'*3)
            e=dict(self.raw,detection_evidence=['zero_badge','banner_onset','rotation'],
                   cost_before=-3.86,cost_after=-3.91)
            project(self.root,[e],dict(battle_starts=[0]))
            if paused:
                self.assertIsNone(e['observed_net_drop'])
            else:
                self.assertEqual((e['cost_before_timestamp'],e['cost_after_timestamp']),(.9,1.))
                self.assertEqual((e['observed_net_drop'],e['estimated_actual_cost']),(-.08,0))
